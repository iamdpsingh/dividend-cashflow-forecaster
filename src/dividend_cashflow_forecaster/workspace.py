"""Private standalone research-run store with actor-bound receipts and verifiable recovery.

Local policy/key/clock owners are trusted. This is not remote IAM or hostile-host protection.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from .boundary import (
    Identifier,
    Model,
    Policy,
    Request,
    admitted,
    canonical,
    digest,
    execute,
    read_json,
    serial,
)
from .engine import PROJECT_ID

SCHEMA = """
CREATE TABLE runs (
 operation_key TEXT PRIMARY KEY,
 principal TEXT NOT NULL,
 request_sha256 TEXT NOT NULL,
 result_sha256 TEXT NOT NULL,
 result_json TEXT,
 created_at TEXT NOT NULL,
 expires_at TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('ACTIVE','PURGED'))
);
CREATE TABLE audit (
 sequence INTEGER PRIMARY KEY,
 event_json TEXT NOT NULL,
 previous_hmac TEXT NOT NULL,
 event_hmac TEXT NOT NULL
);
PRAGMA user_version=1;
"""
ZERO = "0" * 64


class WorkspacePolicy(Model):
    schema_version: Literal["fintech-workspace-policy-v1"]
    core_policy: Policy
    permissions: list[Literal["run", "read", "export", "backup", "restore", "purge"]]
    retention_days: Annotated[int, Field(ge=1, le=3650)]
    rights_basis: Literal["project_owned_synthetic", "operator_verified_research_storage"]
    max_storage_bytes: Annotated[int, Field(ge=1_000_000, le=1_000_000_000)] = 64_000_000


def stamp(value):
    if value.tzinfo is None or value.utcoffset().total_seconds() != 0:
        raise ValueError("Workspace clock must be aware UTC")
    return value.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def signature(key, purpose, value):
    return hmac.new(key, (purpose + "|" + canonical(value)).encode(), hashlib.sha256).hexdigest()


def write_private(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(data)


def snapshot_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@contextmanager
def verified_snapshot(snapshot, expected, limit, root):
    # Copy only the main database. Untrusted WAL and journal sidecars never enter SQLite.
    with tempfile.TemporaryDirectory(dir=root, prefix=".restore-") as folder:
        staged = Path(folder) / "runs.sqlite"
        checksum = hashlib.sha256()
        total = 0
        with snapshot.open("rb") as source, staged.open("xb") as target:
            while block := source.read(256 * 1024):
                total += len(block)
                if total > limit:
                    raise ValueError("Backup storage budget exceeded")
                checksum.update(block)
                target.write(block)
        if checksum.hexdigest() != expected:
            raise ValueError("Backup hash verification failed")
        db = sqlite3.connect(staged.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.row_factory = sqlite3.Row
            yield db
        finally:
            db.close()


class Workspace:
    def __init__(self, root, *, clock=None):
        self.root = Path(root)
        self.clock = clock or (lambda: datetime.now(UTC))
        for file in [
            self.root,
            self.root / "policy.json",
            self.root / "audit.key",
            self.root / "identity.json",
            self.root / "runs.sqlite",
        ]:
            if file.is_symlink() or not (file.is_dir() if file == self.root else file.is_file()):
                raise ValueError("Missing workspace file or symlink rejected")
            if file.stat().st_mode & 0o077:
                raise ValueError("Workspace files must be private")
        if self.root.stat().st_mode & 0o077:
            raise ValueError("Workspace directory must be private (0700)")
        if (self.root / "audit.key").stat().st_size != 64:
            raise ValueError("Invalid workspace audit key size")
        self.key = bytes.fromhex((self.root / "audit.key").read_text())
        if len(self.key) != 32:
            raise ValueError("Invalid workspace audit key")
        policy_raw = read_json(str(self.root / "policy.json"))
        self.policy = WorkspacePolicy.model_validate(policy_raw)
        self.policy_raw = policy_raw
        self.policy_sha256 = digest(policy_raw)
        identity = read_json(str(self.root / "identity.json"))
        self.identity_sha256 = digest(identity)
        claimed = identity.pop("signature")
        if (
            identity.get("schema_version") != "fintech-workspace-v1"
            or identity.get("project_id") != PROJECT_ID
            or identity.get("policy_sha256") != self.policy_sha256
            or not hmac.compare_digest(claimed, signature(self.key, "identity", identity))
        ):
            raise ValueError("Workspace identity/policy integrity failed")
        self.db_path = self.root / "runs.sqlite"

    @classmethod
    def initialize(cls, root, policy, *, clock=None):
        target = Path(root)
        if target.exists() or target.is_symlink():
            raise ValueError("Choose a new workspace; never overwrite existing state")
        validated = WorkspacePolicy.model_validate(policy)
        if not validated.permissions or len(validated.permissions) != len(
            set(validated.permissions)
        ):
            raise ValueError("Explicit unique workspace permissions required")
        clock = clock or (lambda: datetime.now(UTC))
        created = stamp(clock())
        target.mkdir(parents=True, mode=0o700)
        key = secrets.token_bytes(32)
        write_private(target / "audit.key", key.hex())
        write_private(target / "policy.json", canonical(policy) + "\n")
        db = sqlite3.connect(target / "runs.sqlite")
        try:
            db.executescript(SCHEMA)
        finally:
            db.close()
        (target / "runs.sqlite").chmod(0o600)
        identity = {
            "schema_version": "fintech-workspace-v1",
            "project_id": PROJECT_ID,
            "policy_sha256": digest(policy),
            "created_at": created,
        }
        write_private(
            target / "identity.json",
            canonical({**identity, "signature": signature(key, "identity", identity)}) + "\n",
        )
        return cls(target, clock=clock)

    def authorize(self, principal, permission):
        if (
            principal != self.policy.core_policy.principal
            or permission not in self.policy.permissions
        ):
            raise ValueError("Workspace permission denied")
        # Reopen metadata only. No SQLite connection or write precedes authorization.
        try:
            current = Workspace(self.root, clock=self.clock)
        except (ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
            raise ValueError("Workspace identity or policy changed") from exc
        if (
            not hmac.compare_digest(current.key, self.key)
            or current.policy_sha256 != self.policy_sha256
            or current.policy != self.policy
            or current.policy_raw != self.policy_raw
            or current.identity_sha256 != self.identity_sha256
        ):
            raise ValueError("Workspace identity or policy changed")

    @contextmanager
    def connect(self, *, write=False):
        if self.db_path.is_symlink() or not self.db_path.is_file():
            raise ValueError("Missing workspace database or symlink rejected")
        connection = sqlite3.connect(
            self.db_path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA trusted_schema=OFF")
            connection.execute("PRAGMA secure_delete=ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            self.check_schema(connection)
            self.check_columns(connection)
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def check_schema(db):
        objects = db.execute(
            "SELECT type,name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
        ).fetchall()
        if {(r["type"], r["name"]) for r in objects} != {
            ("table", "runs"),
            ("table", "audit"),
        } or db.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise ValueError("Unsupported workspace schema or unexpected database objects")

    @staticmethod
    def check_columns(db):
        expected = {
            "runs": [
                "operation_key",
                "principal",
                "request_sha256",
                "result_sha256",
                "result_json",
                "created_at",
                "expires_at",
                "status",
            ],
            "audit": ["sequence", "event_json", "previous_hmac", "event_hmac"],
        }
        for table, columns in expected.items():
            if [row[1] for row in db.execute("PRAGMA table_info(" + table + ")")] != columns:
                raise ValueError("Unsupported workspace table layout")

    def verify_store(self, db):
        self.check_columns(db)
        previous = ZERO
        sequence = 0
        expected = {}
        claims = set()
        for row in db.execute("SELECT * FROM audit ORDER BY sequence"):
            sequence += 1
            event = json.loads(row["event_json"])
            if (
                row["sequence"] != sequence
                or row["previous_hmac"] != previous
                or not hmac.compare_digest(
                    row["event_hmac"],
                    signature(self.key, "audit", {"previous": previous, "event": event}),
                )
            ):
                raise ValueError("Workspace audit chain integrity failed")
            if (
                event.get("project_id") != PROJECT_ID
                or event.get("policy_sha256") != self.policy_sha256
            ):
                raise ValueError("Audit identity/policy mismatch")
            kind = event["action"]
            if kind == "RUN_COMMITTED":
                if event["operation_key"] in expected:
                    raise ValueError("Duplicate signed run receipt")
                expected[event["operation_key"]] = {
                    k: event[k]
                    for k in [
                        "principal",
                        "request_sha256",
                        "result_sha256",
                        "created_at",
                        "expires_at",
                        "status",
                    ]
                }
            elif kind == "RUN_PURGED":
                if event["operation_key"] not in expected:
                    raise ValueError("Unmatched purge receipt")
                expected[event["operation_key"]]["status"] = "PURGED"
            elif kind == "HOLDOUT_CLAIMED":
                if event.get("holdout_sha256") in claims:
                    raise ValueError("Duplicate holdout admission")
                claims.add(event["holdout_sha256"])
            elif kind != "RESTORED":
                raise ValueError("Unknown audit operation")
            previous = row["event_hmac"]
        observed = set()
        for row in db.execute("SELECT * FROM runs"):
            observed.add(row["operation_key"])
            wanted = expected.get(row["operation_key"])
            if wanted is None or any(row[k] != value for k, value in wanted.items()):
                raise ValueError("Run metadata differs from signed receipt")
            if row["status"] == "ACTIVE":
                if (
                    row["result_json"] is None
                    or digest(json.loads(row["result_json"])) != row["result_sha256"]
                ):
                    raise ValueError("Stored research result integrity failed")
            elif row["result_json"] is not None:
                raise ValueError("Purged record retained result data")
        if observed != set(expected):
            raise ValueError("Signed run receipts are missing from state")
        return {
            "sequence": sequence,
            "head_hmac": previous,
            "runs": len(observed),
            "policy_sha256": self.policy_sha256,
            "project_id": PROJECT_ID,
        }

    def append_audit(self, db, event):
        head = db.execute(
            "SELECT sequence,event_hmac FROM audit ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
        sequence = 1 if head is None else head["sequence"] + 1
        previous = ZERO if head is None else head["event_hmac"]
        event = {**event, "project_id": PROJECT_ID, "policy_sha256": self.policy_sha256}
        signed = signature(self.key, "audit", {"previous": previous, "event": event})
        db.execute(
            "INSERT INTO audit VALUES (?,?,?,?)", (sequence, canonical(event), previous, signed)
        )

    def run(self, raw, principal, operation_key):
        self.authorize(principal, "run")
        TypeAdapter(Identifier).validate_python(operation_key)
        now = self.clock()
        created = stamp(now)
        request_hash = digest(raw)
        if len(canonical(raw).encode()) > 2_000_000:
            raise ValueError("Request byte budget exceeded")
        admitted(Request.model_validate(raw), self.policy.core_policy, principal, now)
        with self.connect(write=True) as db:
            self.verify_store(db)
            existing = db.execute(
                "SELECT * FROM runs WHERE operation_key=?", (operation_key,)
            ).fetchone()
            if existing:
                if existing["principal"] != principal or existing["request_sha256"] != request_hash:
                    raise ValueError("Idempotency key bound to another actor/input")
                if existing["status"] != "ACTIVE" or existing["expires_at"] <= created:
                    raise ValueError("Research receipt is expired or purged")
                return json.loads(existing["result_json"])
            if db.execute("SELECT count(*) FROM runs").fetchone()[0] >= 1000:
                raise ValueError("Workspace run-count budget exceeded")

            def guard(holdout, scope):
                scope = serial(scope)
                # Commit the signed claim BEFORE any evaluation, including failed evaluations.
                for prior in db.execute("SELECT event_json FROM audit"):
                    event = json.loads(prior["event_json"])
                    if event["action"] == "HOLDOUT_CLAIMED" and (
                        event["holdout_sha256"] == holdout
                        or (
                            event["scope"]["instrument"] == scope["instrument"]
                            and event["scope"]["start_at"] <= scope["end_at"]
                            and scope["start_at"] <= event["scope"]["end_at"]
                        )
                    ):
                        raise ValueError(
                            "Holdout already evaluated or reserved; use an untouched evaluation set"
                        )
                self.append_audit(
                    db,
                    {
                        "action": "HOLDOUT_CLAIMED",
                        "holdout_sha256": holdout,
                        "scope": scope,
                        "operation_key": operation_key,
                        "principal": principal,
                        "at": created,
                    },
                )
                db.commit()
                db.execute("BEGIN IMMEDIATE")
                self.verify_store(db)

            kwargs = {"holdout_guard": guard} if PROJECT_ID == "QSP-03" else {}
            result = execute(raw, self.policy_raw["core_policy"], principal, now=now, **kwargs)
            encoded = canonical(result)
            if (
                len(encoded.encode()) > 8_000_000
                or self.db_path.stat().st_size + len(encoded.encode())
                > self.policy.max_storage_bytes
            ):
                raise ValueError("Workspace result/storage budget exceeded")
            expires = stamp(now + timedelta(days=self.policy.retention_days))
            result_hash = digest(result)
            db.execute(
                "INSERT INTO runs VALUES (?,?,?,?,?,?,?,?)",
                (
                    operation_key,
                    principal,
                    request_hash,
                    result_hash,
                    encoded,
                    created,
                    expires,
                    "ACTIVE",
                ),
            )
            self.append_audit(
                db,
                {
                    "action": "RUN_COMMITTED",
                    "operation_key": operation_key,
                    "principal": principal,
                    "request_sha256": request_hash,
                    "result_sha256": result_hash,
                    "created_at": created,
                    "expires_at": expires,
                    "status": "ACTIVE",
                },
            )
            self.verify_store(db)
        return result

    def get(self, principal, operation_key, *, export=False):
        self.authorize(principal, "export" if export else "read")
        TypeAdapter(Identifier).validate_python(operation_key)
        now = stamp(self.clock())
        with self.connect() as db:
            self.verify_store(db)
            row = db.execute(
                "SELECT * FROM runs WHERE operation_key=? AND principal=?",
                (operation_key, principal),
            ).fetchone()
            if row is None or row["status"] != "ACTIVE" or row["expires_at"] <= now:
                raise ValueError("No eligible stored result")
            return json.loads(row["result_json"])

    def list(self, principal):
        self.authorize(principal, "read")
        now = stamp(self.clock())
        with self.connect() as db:
            self.verify_store(db)
            return [
                dict(r)
                for r in db.execute(
                    "SELECT operation_key,result_sha256,created_at,expires_at FROM runs WHERE principal=? AND status='ACTIVE' AND expires_at>? ORDER BY created_at,operation_key",
                    (principal, now),
                )
            ]

    def verify(self, principal):
        self.authorize(principal, "read")
        with self.connect() as db:
            return self.verify_store(db)

    def purge(self, principal):
        self.authorize(principal, "purge")
        now = stamp(self.clock())
        count = 0
        with self.connect(write=True) as db:
            self.verify_store(db)
            expired = db.execute(
                "SELECT operation_key FROM runs WHERE status='ACTIVE' AND expires_at<=?", (now,)
            ).fetchall()
            for row in expired:
                db.execute(
                    "UPDATE runs SET result_json=NULL,status='PURGED' WHERE operation_key=?",
                    (row["operation_key"],),
                )
                self.append_audit(
                    db,
                    {
                        "action": "RUN_PURGED",
                        "operation_key": row["operation_key"],
                        "principal": principal,
                        "at": now,
                    },
                )
                count += 1
            self.verify_store(db)
        return {
            "purged": count,
            "at": now,
            "note": "logical deletion and SQLite secure_delete; no SSD/host secure-erasure certification",
        }

    def backup(self, principal, destination):
        self.authorize(principal, "backup")
        dest = Path(destination)
        if dest.exists() or dest.is_symlink() or dest.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("Backup needs a new external directory")
        dest.mkdir(parents=True, mode=0o700)
        snapshot = dest / "runs.sqlite"
        target = sqlite3.connect(snapshot)
        # sqlite backup reads a consistent committed database snapshot.
        source = sqlite3.connect(self.db_path)
        try:
            source.backup(target)
        finally:
            source.close()
            target.close()
        snapshot.chmod(0o600)
        db = sqlite3.connect(snapshot)
        db.row_factory = sqlite3.Row
        try:
            self.check_schema(db)
            checkpoint = self.verify_store(db)
        finally:
            db.close()
        unsigned = {
            "schema_version": "fintech-workspace-backup-v1",
            "project_id": PROJECT_ID,
            "policy_sha256": self.policy_sha256,
            "key_sha256": hashlib.sha256(self.key).hexdigest(),
            "db_sha256": snapshot_hash(snapshot),
            "checkpoint": checkpoint,
            "created_at": stamp(self.clock()),
        }
        write_private(
            dest / "manifest.json",
            canonical({**unsigned, "signature": signature(self.key, "backup", unsigned)}) + "\n",
        )
        return {"path": str(dest), "checkpoint": checkpoint, "key_included": False}

    def restore(self, principal, backup, *, acknowledge_rollback=False):
        self.authorize(principal, "restore")
        if not acknowledge_rollback:
            raise ValueError(
                "Explicit acknowledgement required: restore discards newer workspace runs"
            )
        source_root = Path(backup)
        snapshot = source_root / "runs.sqlite"
        manifest_path = source_root / "manifest.json"
        if any(p.is_symlink() for p in [source_root, snapshot, manifest_path]):
            raise ValueError("Backup symlink rejected")
        if not snapshot.is_file() or not manifest_path.is_file():
            raise ValueError("Regular backup files required")
        if snapshot.stat().st_size > self.policy.max_storage_bytes:
            raise ValueError("Backup storage budget exceeded")
        manifest = read_json(str(manifest_path))
        claimed = manifest.pop("signature")
        if (
            manifest.get("schema_version") != "fintech-workspace-backup-v1"
            or manifest.get("project_id") != PROJECT_ID
            or manifest.get("policy_sha256") != self.policy_sha256
            or manifest.get("key_sha256") != hashlib.sha256(self.key).hexdigest()
            or not hmac.compare_digest(claimed, signature(self.key, "backup", manifest))
        ):
            raise ValueError("Backup manifest/key/policy/hash verification failed")
        with verified_snapshot(
            snapshot, manifest["db_sha256"], self.policy.max_storage_bytes, self.root
        ) as source:
            self.check_schema(source)
            if (
                source.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                or self.verify_store(source) != manifest["checkpoint"]
            ):
                raise ValueError("Backup integrity/checkpoint failed")
            # Validation precedes an atomic live transaction. Failed restore preserves live state.
            with self.connect(write=True) as live:
                live.execute("DELETE FROM runs")
                live.execute("DELETE FROM audit")
                for row in source.execute("SELECT * FROM runs"):
                    live.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?)", tuple(row))
                for row in source.execute("SELECT * FROM audit ORDER BY sequence"):
                    live.execute("INSERT INTO audit VALUES (?,?,?,?)", tuple(row))
                self.append_audit(
                    live,
                    {
                        "action": "RESTORED",
                        "principal": principal,
                        "backup_db_sha256": manifest["db_sha256"],
                        "at": stamp(self.clock()),
                    },
                )
                restored = self.verify_store(live)
        return {"restored": True, "checkpoint": restored}


def main():
    import argparse
    import sys

    from pydantic import ValidationError

    from .boundary import read_json

    parser = argparse.ArgumentParser(
        description=f"{PROJECT_ID}: private local research receipts; trusted host identity"
    )
    parser.add_argument("--root", required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--policy", required=True)
    for name in ["run", "list", "get", "export", "verify", "purge", "backup", "restore"]:
        command = sub.add_parser(name)
        command.add_argument("--principal", required=True)
        if name in ["run", "get", "export"]:
            command.add_argument("--operation-key", required=True)
        if name == "run":
            command.add_argument("--file", required=True)
        if name in ["backup", "restore"]:
            command.add_argument("--directory", required=True)
        if name == "restore":
            command.add_argument("--acknowledge-rollback", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "init":
            Workspace.initialize(args.root, read_json(args.policy))
            result = {"initialized": True, "project_id": PROJECT_ID}
        else:
            workspace = Workspace(args.root)
            if args.command == "run":
                result = workspace.run(read_json(args.file), args.principal, args.operation_key)
            elif args.command in ["get", "export"]:
                result = workspace.get(
                    args.principal, args.operation_key, export=args.command == "export"
                )
            elif args.command == "backup":
                result = workspace.backup(args.principal, args.directory)
            elif args.command == "restore":
                result = workspace.restore(
                    args.principal, args.directory, acknowledge_rollback=args.acknowledge_rollback
                )
            else:
                result = getattr(workspace, args.command)(args.principal)
        print(canonical(result))
        return 0
    except (ValueError, OSError, sqlite3.Error, ValidationError):
        print(
            "Workspace request rejected; check permissions, integrity, inputs and recovery policy.",
            file=sys.stderr,
        )
        return 2
