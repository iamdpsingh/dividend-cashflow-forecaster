import copy
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from decimal import ROUND_UP, Inexact, localcontext
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from dividend_cashflow_forecaster.boundary import (
    Policy,
    Request,
    Result,
    canonical,
    decimal_value,
    digest,
    execute,
    read_json,
)
from dividend_cashflow_forecaster.engine import Options, payload_schema

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)


@pytest.fixture
def sample():
    return json.loads((ROOT / "examples/request.json").read_text())


@pytest.fixture
def policy():
    return json.loads((ROOT / "examples/policy.json").read_text())


def run(sample, policy):
    return execute(sample, policy, "researcher", now=NOW)


def test_fixture_schema_and_deterministic_result(sample, policy):
    Draft202012Validator(Request.model_json_schema()).validate(sample)
    Draft202012Validator(Policy.model_json_schema()).validate(policy)
    Draft202012Validator(Options.model_json_schema()).validate(sample["options"])
    for record in sample["records"]:
        Draft202012Validator(payload_schema()).validate(record["payload"])
    result = run(sample, policy)
    Draft202012Validator(Result.model_json_schema()).validate(result)
    assert result == run(sample, policy)
    assert result["output_sha256"] == digest(result["data"])
    later = execute(sample, policy, "researcher", now=NOW + timedelta(seconds=1))
    assert later["run_id"] == result["run_id"] and later["output_sha256"] == result["output_sha256"]
    assert later["generated_at"] != result["generated_at"]


@pytest.mark.parametrize(
    "change",
    [
        "schema",
        "field",
        "principal",
        "right",
        "integrity",
        "future_capture",
        "duplicate_source",
        "empty_policy",
    ],
)
def test_boundary_rejects(sample, policy, change):
    principal = "researcher"
    if change == "schema":
        sample["schema_version"] = "v99"
    elif change == "field":
        sample["unexpected"] = "ignored?"
    elif change == "principal":
        principal = "intruder"
    elif change == "right":
        sample["records"][0]["rights"] = "unknown"
    elif change == "integrity":
        sample["records"][0]["payload_sha256"] = "0" * 64
    elif change == "future_capture":
        sample["records"][0]["captured_at"] = "2030-01-01T00:00:00Z"
    elif change == "duplicate_source":
        sample["records"].append(copy.deepcopy(sample["records"][0]))
    elif change == "empty_policy":
        policy["permitted_sources"] = []
    with pytest.raises(ValueError):
        execute(sample, policy, principal, now=NOW)


def test_denied_malformed_source_never_reaches_domain(sample, policy):
    baseline = run(sample, policy)
    denied = copy.deepcopy(sample["records"][0])
    denied.update(
        source_id="denied", payload={"private": "NEVER DISCLOSE"}, payload_sha256="0" * 64
    )
    sample["records"].append(denied)
    result = run(sample, policy)
    assert result["data"] == baseline["data"]
    assert "denied" not in result["source_ids"]
    assert "NEVER DISCLOSE" not in canonical(result)


def test_temporal_capture_boundary_and_public_history(sample, policy):
    cutoff = sample["as_of"]
    capture = (
        (datetime.fromisoformat(cutoff.replace("Z", "+00:00")) + timedelta(seconds=1))
        .isoformat()
        .replace("+00:00", "Z")
    )
    for r in sample["records"]:
        r["published_at"] = cutoff
        r["captured_at"] = capture
    with pytest.raises(ValueError):
        run(sample, policy)
    sample["knowledge_mode"] = "PUBLIC_HISTORY"
    with pytest.raises(ValueError):
        run(sample, policy)
    for r in sample["records"]:
        r["archived_publication_proven"] = True
    public = run(sample, policy)
    sample["knowledge_mode"] = "SYSTEM_KNOWN"
    for r in sample["records"]:
        r["captured_at"] = cutoff
    system = run(sample, policy)
    assert public["data"] == system["data"] or public["project_id"] == "MDP-02"


def test_future_publication_not_visible(sample, policy):
    for r in sample["records"]:
        r["published_at"] = "2030-01-01T00:00:00Z"
    with pytest.raises(ValueError):
        run(sample, policy)


@pytest.mark.parametrize("stamp", ["2026-01-01T00:00:00", "2026-01-01T05:30:00+05:30"])
def test_non_utc_rejected(sample, policy, stamp):
    sample["as_of"] = stamp
    with pytest.raises(ValueError):
        run(sample, policy)


@pytest.mark.parametrize(
    "value", [0.1, 1, True, "NaN", "Infinity", "1e100", "0.12345678901234567890123456789012345"]
)
def test_financial_decimal_contract(value):
    with pytest.raises(ValueError):
        decimal_value(value)


def test_json_duplicate_nonfinite_and_byte_budget(tmp_path):
    p = tmp_path / "invalid.json"
    for content in ['{"x":1,"x":2}', '{"x":NaN}', "[" * 200000]:
        p.write_text(content)
        with pytest.raises((ValueError, RecursionError)):
            read_json(str(p))
    p.write_text(" " * 2_000_001)
    with pytest.raises(ValueError):
        read_json(str(p))


def test_cli_real_process_and_redacted_errors(tmp_path):
    args = [sys.executable, "-m", "dividend_cashflow_forecaster"]
    result = subprocess.run(
        [
            *args,
            "run",
            "--file",
            str(ROOT / "examples/request.json"),
            "--policy",
            str(ROOT / "examples/policy.json"),
            "--principal",
            "researcher",
        ],
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    assert json.loads(result.stdout)["schema_version"] == "mdp-result-v1"
    invalid = tmp_path / "bad.json"
    invalid.write_text('{"private":"SENSITIVE-CONTENT"}')
    rejected = subprocess.run(
        [
            *args,
            "run",
            "--file",
            str(invalid),
            "--policy",
            str(ROOT / "examples/policy.json"),
            "--principal",
            "researcher",
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert rejected.returncode == 2 and rejected.stdout == ""
    assert "SENSITIVE-CONTENT" not in rejected.stderr and "REQUEST_REJECTED" in rejected.stderr
    report = subprocess.run(
        [
            *args,
            "run",
            "--file",
            str(ROOT / "examples/request.json"),
            "--policy",
            str(ROOT / "examples/policy.json"),
            "--principal",
            "researcher",
            "--format",
            "markdown",
        ],
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    assert "research report" in report.stdout and "Output SHA-256" in report.stdout
    for kind in ["request", "result", "policy", "payload", "options"]:
        schema = subprocess.run(
            [*args, "schema", "--kind", kind],
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )
        Draft202012Validator.check_schema(json.loads(schema.stdout))


@pytest.mark.parametrize("kind", ["request", "result", "policy", "payload", "options"])
def test_schema_command_inprocess(monkeypatch, capsys, kind):
    from dividend_cashflow_forecaster.boundary import main

    monkeypatch.setattr(sys, "argv", ["cli", "schema", "--kind", kind])
    assert main() == 0
    Draft202012Validator.check_schema(json.loads(capsys.readouterr().out))


@pytest.mark.parametrize("format", ["json", "markdown"])
def test_run_command_inprocess(monkeypatch, capsys, format):
    from dividend_cashflow_forecaster.boundary import main

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cli",
            "run",
            "--file",
            str(ROOT / "examples/request.json"),
            "--policy",
            str(ROOT / "examples/policy.json"),
            "--principal",
            "researcher",
            "--format",
            format,
        ],
    )
    assert main() == 0
    text = capsys.readouterr().out
    assert ("mdp-result-v1" in text) if format == "json" else ("research report" in text)


def test_missing_file_cli_rejected(monkeypatch, capsys):
    from dividend_cashflow_forecaster.boundary import main

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cli",
            "run",
            "--file",
            "missing-input",
            "--policy",
            "missing-policy",
            "--principal",
            "researcher",
        ],
    )
    assert main() == 2
    assert "REQUEST_REJECTED" in capsys.readouterr().err


def test_naive_test_clock_and_invalid_date_rejected(sample, policy):
    with pytest.raises(ValueError):
        execute(sample, policy, "researcher", now=datetime(2026, 12, 5))
    sample["as_of"] = "not-a-timestamp"
    with pytest.raises(ValueError):
        run(sample, policy)


def test_committed_schemas_match_runtime_contract():
    expected = {
        "request": Request.model_json_schema(),
        "result": Result.model_json_schema(),
        "policy": Policy.model_json_schema(),
        "payload": payload_schema(),
        "options": Options.model_json_schema(),
    }
    for kind, schema in expected.items():
        assert json.loads((ROOT / "schemas" / f"{kind}-v1.json").read_text()) == schema


@pytest.mark.parametrize("sign", ["", "-"])
def test_decimal_limit_is_exact(sign):
    with localcontext() as caller:
        caller.prec = 6
        assert decimal_value(sign + "1000000000000000000") == int(sign + "1000000000000000000")
        with pytest.raises(ValueError, match="precision/range"):
            decimal_value(sign + "1000000000000000000.000000000000001")


def test_decimal_context_isolation(sample, policy):
    expected = run(sample, policy)
    with localcontext() as caller:
        caller.prec = 6
        caller.rounding = ROUND_UP
        caller.traps[Inexact] = True
        assert run(sample, policy) == expected
        assert caller.prec == 6 and caller.traps[Inexact]
