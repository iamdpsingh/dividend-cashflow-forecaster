"""Versioned local research boundary. Host identity, rights and clocks are trusted."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import UTC, date, datetime
from decimal import Context, Decimal, InvalidOperation, localcontext
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

MAX_BYTES = 2_000_000


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


def decimal_value(value: Any) -> Decimal:
    if (
        not isinstance(value, str)
        or len(value) > 80
        or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", value)
    ):
        raise ValueError("Decimal string required")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal") from exc
    if (
        not result.is_finite()
        or len(result.as_tuple().digits) > 34
        or abs(result.as_tuple().exponent) > 18
        or result.copy_abs() > Decimal("1e18")
    ):
        raise ValueError("Decimal outside precision/range contract")
    return result


def utc(value: Any) -> datetime:
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("Aware UTC timestamp required")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset().total_seconds() != 0:
        raise ValueError("UTC offset required")
    return result.astimezone(UTC)


def day(value: Any) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("ISO date required")
    return date.fromisoformat(value)


Money = Annotated[Decimal, BeforeValidator(decimal_value, json_schema_input_type=str)]
Positive = Annotated[Money, Field(gt=0)]
Nonnegative = Annotated[Money, Field(ge=0)]
Probability = Annotated[Money, Field(ge=0, le=1)]
Timestamp = Annotated[datetime, BeforeValidator(utc, json_schema_input_type=str)]
Day = Annotated[date, BeforeValidator(day, json_schema_input_type=str)]
Identifier = Annotated[
    str, Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:/-]*$")
]
Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


def serial(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, BaseModel):
        return serial(value.model_dump())
    if isinstance(value, dict):
        return {str(k): serial(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [serial(v) for v in value]
    return value


def canonical(value: Any) -> str:
    return json.dumps(
        serial(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class Record(Model):
    source_id: Identifier
    published_at: Timestamp
    captured_at: Timestamp
    rights: Literal["synthetic", "licensed", "unknown"]
    archived_publication_proven: bool = False
    payload_sha256: Hash
    payload: dict[str, Any]


class Request(Model):
    schema_version: Literal["mdp-request-v1"]
    dataset_id: Identifier
    as_of: Timestamp
    knowledge_mode: Literal["SYSTEM_KNOWN", "PUBLIC_HISTORY"] = "SYSTEM_KNOWN"
    records: Annotated[list[Record], Field(min_length=1, max_length=4000)]
    options: dict[str, Any]


class Policy(Model):
    schema_version: Literal["mdp-policy-v1"]
    principal: Identifier
    permitted_sources: Annotated[list[Identifier], Field(max_length=4000)]
    permitted_rights: list[Literal["synthetic", "licensed"]]


class Result(Model):
    schema_version: Literal["mdp-result-v1"] = "mdp-result-v1"
    project_id: Identifier
    engine_version: Literal["0.1.0"] = "0.1.0"
    run_id: Hash
    input_sha256: Hash
    policy_sha256: Hash
    output_sha256: Hash
    generated_at: Timestamp
    as_of: Timestamp
    knowledge_mode: Literal["SYSTEM_KNOWN", "PUBLIC_HISTORY"]
    source_ids: list[Identifier]
    warnings: list[str]
    data: dict[str, Any]


def no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def read_json(path: str) -> Any:
    with Path(path).open("rb") as handle:
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Input byte budget exceeded")

    def nonfinite(_: str) -> None:
        raise ValueError("Nonfinite JSON value")

    return json.loads(raw, object_pairs_hook=no_duplicates, parse_constant=nonfinite)


def admitted(request: Request, policy: Policy, principal: str, now: datetime) -> list[Record]:
    if principal != policy.principal:
        raise ValueError("Permission denied")
    seen = set()
    result = []
    for record in request.records:
        if record.source_id in seen:
            raise ValueError("Duplicate source ID")
        seen.add(record.source_id)
        # Denied/future records never enter hashing, parsing, aggregation or model context.
        if record.source_id not in policy.permitted_sources:
            continue
        if record.rights not in policy.permitted_rights:
            raise ValueError("Unknown or ungranted data rights")
        if record.published_at > now:
            raise ValueError("Publication timestamp is in the future")
        if record.captured_at > now:
            raise ValueError("Capture timestamp is in the future")
        if record.published_at > request.as_of:
            continue
        if request.knowledge_mode == "SYSTEM_KNOWN" and record.captured_at > request.as_of:
            continue
        if (
            request.knowledge_mode == "PUBLIC_HISTORY"
            and record.captured_at > request.as_of
            and not record.archived_publication_proven
        ):
            continue
        if record.payload_sha256 != digest(record.payload):
            raise ValueError("Payload integrity failed")
        result.append(record)
    if not result:
        raise ValueError("No eligible authorized evidence")
    return result


def execute(raw: dict, policy_raw: dict, principal: str, *, now: datetime | None = None) -> dict:
    from .engine import PROJECT_ID, analyze

    request = Request.model_validate(raw)
    policy = Policy.model_validate(policy_raw)
    clock = now or datetime.now(UTC)
    if clock.tzinfo is None or clock.utcoffset().total_seconds() != 0:
        raise ValueError("UTC clock required")
    records = admitted(request, policy, principal, clock)
    with localcontext(Context(prec=60)):
        data, warnings = analyze(records, request.options, request.as_of)
    result = serial(data)
    input_hash, policy_hash = digest(raw), digest(policy_raw)
    output = {
        "schema_version": "mdp-result-v1",
        "project_id": PROJECT_ID,
        "engine_version": "0.1.0",
        "run_id": digest([PROJECT_ID, "0.1.0", input_hash, policy_hash, principal]),
        "input_sha256": input_hash,
        "policy_sha256": policy_hash,
        "output_sha256": digest(result),
        "generated_at": serial(clock),
        "as_of": serial(request.as_of),
        "knowledge_mode": request.knowledge_mode,
        "source_ids": sorted(r.source_id for r in records),
        "warnings": warnings,
        "data": result,
    }
    Result.model_validate(output)
    return output


def main() -> int:
    from .engine import PROJECT_ID, Options, payload_schema

    parser = argparse.ArgumentParser(
        description=f"{PROJECT_ID} offline research; no live acquisition or orders"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    schema = sub.add_parser("schema")
    schema.add_argument(
        "--kind", choices=["request", "result", "policy", "payload", "options"], default="request"
    )
    run = sub.add_parser("run")
    run.add_argument("--file", required=True)
    run.add_argument(
        "--policy",
        required=True,
        help="Host-trusted policy file, never taken from source documents",
    )
    run.add_argument(
        "--principal", required=True, help="Host-trusted local identity; not remote authentication"
    )
    run.add_argument("--format", choices=["json", "markdown"], default="json")
    args = parser.parse_args()
    if args.command == "schema":
        schema_value = (
            payload_schema()
            if args.kind == "payload"
            else {"request": Request, "result": Result, "policy": Policy, "options": Options}[
                args.kind
            ].model_json_schema()
        )
        print(json.dumps(schema_value, indent=2))
        return 0
    try:
        result = execute(read_json(args.file), read_json(args.policy), args.principal)
        encoded = canonical(result)
        if args.format == "markdown":
            encoded = (
                f"# {PROJECT_ID} research report\n\nMode: {result['knowledge_mode']}; cutoff: {result['as_of']}\n"
                + "\nSources: "
                + ", ".join(result["source_ids"])
                + "\n\nWarnings: "
                + "; ".join(result["warnings"])
                + "\n\n```json\n"
                + json.dumps(result["data"], indent=2, ensure_ascii=False, allow_nan=False)
                + "\n```\n\nOutput SHA-256: "
                + result["output_sha256"]
            )
        if len(encoded.encode()) > 8_000_000:
            raise ValueError("Output budget exceeded")
        print(encoded)
        return 0
    except (ValueError, ValidationError, OSError, RecursionError, ArithmeticError):
        # Do not echo potentially private source text, credentials, paths or validation payloads.
        print(
            '{"error":{"code":"REQUEST_REJECTED","message":"Invalid, unauthorized, unavailable or unverifiable input"}}',
            file=sys.stderr,
        )
        return 2
