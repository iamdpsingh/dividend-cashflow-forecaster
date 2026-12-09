import copy
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dividend_cashflow_forecaster.workspace import Workspace, main

NOW = datetime(2026, 12, 5, 18, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def setup(tmp_path):
    raw = json.loads((ROOT / "examples/request.json").read_text())
    policy = json.loads((ROOT / "examples/workspace-policy.json").read_text())
    time = [NOW]
    workspace = Workspace.initialize(tmp_path / "private", policy, clock=lambda: time[0])
    return workspace, raw, policy["core_policy"]["principal"], time


def test_durable_idempotency_and_private_modes(setup):
    workspace, raw, actor, _ = setup
    first = workspace.run(raw, actor, "one")
    assert workspace.run(raw, actor, "one") == first
    reopened = Workspace(workspace.root, clock=lambda: NOW)
    assert reopened.get(actor, "one") == first
    assert reopened.get(actor, "one", export=True) == first
    assert len(reopened.list(actor)) == 1
    assert reopened.verify(actor)["runs"] == 1
    for path in workspace.root.iterdir():
        assert path.stat().st_mode & 0o077 == 0
    with closing(sqlite3.connect(workspace.db_path)) as db, db:
        assert db.execute("select count(*) from audit").fetchone()[0] >= 1
    changed = copy.deepcopy(raw)
    changed["dataset_id"] = "changed"
    with pytest.raises(ValueError, match="Idempotency"):
        workspace.run(changed, actor, "one")


@pytest.mark.parametrize("action", ["run", "read", "export", "backup", "restore", "purge"])
def test_denied_before_state_access(setup, action):
    workspace, _, _, _ = setup
    with pytest.raises(ValueError, match="denied"):
        workspace.authorize("intruder", action)


def test_policy_denial_and_signed_mutation(setup):
    workspace, raw, actor, _ = setup
    policy = json.loads((workspace.root / "policy.json").read_text())
    policy["permissions"].remove("run")
    from dividend_cashflow_forecaster.boundary import canonical

    (workspace.root / "policy.json").write_text(canonical(policy))
    with pytest.raises(ValueError, match="policy changed"):
        workspace.run(raw, actor, "one")
    with pytest.raises(ValueError, match="integrity"):
        Workspace(workspace.root)


@pytest.mark.parametrize("tamper", ["result", "metadata", "audit", "delete", "trigger"])
def test_tamper_fails_closed(setup, tamper):
    workspace, raw, actor, _ = setup
    workspace.run(raw, actor, "one")
    with closing(sqlite3.connect(workspace.db_path)) as db, db:
        sql = {
            "result": "UPDATE runs SET result_json='{}'",
            "metadata": "UPDATE runs SET expires_at='2099'",
            "audit": "UPDATE audit SET event_hmac='broken'",
            "delete": "DELETE FROM runs",
            "trigger": "CREATE TRIGGER hostile AFTER INSERT ON runs BEGIN DELETE FROM audit; END",
        }[tamper]
        db.execute(sql)
    with pytest.raises(ValueError):
        workspace.list(actor)


def test_expiry_tombstones_and_replay_prevention(setup):
    workspace, raw, actor, time = setup
    workspace.run(raw, actor, "one")
    time[0] += timedelta(days=31)
    assert workspace.list(actor) == []
    with pytest.raises(ValueError):
        workspace.get(actor, "one")
    assert workspace.purge(actor)["purged"] == 1
    assert workspace.purge(actor)["purged"] == 0
    assert workspace.verify(actor)["runs"] == 1
    with pytest.raises(ValueError, match="expired or purged"):
        workspace.run(raw, actor, "one")
    with closing(sqlite3.connect(workspace.db_path)) as db, db:
        assert db.execute("SELECT result_json FROM runs").fetchone()[0] is None


def test_backup_restore_and_corruption_preserves_live(setup, tmp_path):
    workspace, raw, actor, _ = setup
    first = workspace.run(raw, actor, "one")
    backup = tmp_path / "snapshot"
    assert workspace.backup(actor, backup)["key_included"] is False
    assert not (backup / "audit.key").exists()
    before = workspace.verify(actor)
    with pytest.raises(ValueError, match="acknowledgement"):
        workspace.restore(actor, backup)
    assert workspace.verify(actor) == before
    assert workspace.restore(actor, backup, acknowledge_rollback=True)["restored"]
    assert workspace.get(actor, "one") == first
    before = workspace.verify(actor)
    with (backup / "runs.sqlite").open("ab") as handle:
        handle.write(b"corruption")
    with pytest.raises(ValueError, match="verification"):
        workspace.restore(actor, backup, acknowledge_rollback=True)
    assert workspace.verify(actor) == before
    with pytest.raises(ValueError):
        workspace.backup(actor, backup)
    with pytest.raises(ValueError):
        workspace.backup(actor, workspace.root / "nested")


def test_missing_and_symlink_database_rejected(setup, tmp_path):
    workspace, _, actor, _ = setup
    original = workspace.db_path.read_bytes()
    workspace.db_path.unlink()
    with pytest.raises(ValueError):
        workspace.verify(actor)
    assert not workspace.db_path.exists()
    target = tmp_path / "elsewhere"
    target.write_bytes(original)
    workspace.db_path.symlink_to(target)
    with pytest.raises(ValueError):
        workspace.verify(actor)
    with pytest.raises(ValueError):
        Workspace(workspace.root)


def test_wrong_key_and_permissive_files(setup):
    workspace, _, _, _ = setup
    (workspace.root / "audit.key").write_text("00" * 32)
    with pytest.raises(ValueError, match="integrity"):
        Workspace(workspace.root)
    (workspace.root / "audit.key").chmod(0o644)
    with pytest.raises(ValueError, match="private"):
        Workspace(workspace.root)


def test_failed_run_leaves_no_result(setup):
    workspace, raw, actor, _ = setup
    broken = copy.deepcopy(raw)
    broken["records"][0]["payload_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        workspace.run(broken, actor, "broken")
    assert workspace.list(actor) == []
    assert workspace.verify(actor)["runs"] == 0


def test_storage_budget_and_atomic_failure(setup, monkeypatch):
    workspace, raw, actor, _ = setup
    import dividend_cashflow_forecaster.workspace as store

    monkeypatch.setattr(store, "execute", lambda *a, **kw: {"data": {}, "large": "x" * 8_000_001})
    with pytest.raises(ValueError, match="budget"):
        workspace.run(raw, actor, "oversized")
    assert workspace.verify(actor)["runs"] == 0


def test_cli_roundtrip_and_redacted_denial(tmp_path, monkeypatch, capsys):
    root = tmp_path / "cli"

    def call(*args):
        monkeypatch.setattr("sys.argv", ["workspace", "--root", str(root), *args])
        return main()

    assert call("init", "--policy", str(ROOT / "examples/workspace-policy.json")) == 0
    policy = json.loads((ROOT / "examples/policy.json").read_text())
    actor = policy["principal"]
    assert (
        call(
            "run",
            "--principal",
            actor,
            "--file",
            str(ROOT / "examples/request.json"),
            "--operation-key",
            "cli",
        )
        == 0
    )
    assert call("get", "--principal", actor, "--operation-key", "cli") == 0
    assert call("list", "--principal", actor) == 0
    assert call("verify", "--principal", actor) == 0
    assert call("get", "--principal", "intruder", "--operation-key", "cli") == 2
    assert "request rejected" in capsys.readouterr().err


def test_cache_rechecks_temporal_admission(setup):
    workspace, raw, actor, time = setup
    workspace.run(raw, actor, "one")
    time[0] = datetime(2000, 1, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="future"):
        workspace.run(raw, actor, "one")


def test_cli_recovery_export_and_purge(setup, tmp_path, monkeypatch, capsys):
    workspace, raw, actor, _ = setup
    workspace.run(raw, actor, "one")

    def call(*args):
        monkeypatch.setattr("sys.argv", ["workspace", "--root", str(workspace.root), *args])
        return main()

    assert call("export", "--principal", actor, "--operation-key", "one") == 0
    assert call("backup", "--principal", actor, "--directory", str(tmp_path / "backup")) == 0
    assert (
        call(
            "restore",
            "--principal",
            actor,
            "--directory",
            str(tmp_path / "backup"),
            "--acknowledge-rollback",
        )
        == 0
    )
    assert call("purge", "--principal", actor) == 0
    assert call("init", "--policy", str(ROOT / "examples/workspace-policy.json")) == 2


@pytest.mark.parametrize("target", ["audit.key", "identity.json", "policy.json", "runs.sqlite"])
def test_open_workspace_rechecks_private_files(setup, tmp_path, target):
    workspace, raw, actor, _ = setup
    expected = workspace.run(raw, actor, "one")
    path = workspace.root / target
    path.chmod(0o644)
    with pytest.raises(ValueError):
        workspace.run(raw, actor, "one")
    with pytest.raises(ValueError):
        workspace.backup(actor, tmp_path / "denied")
    assert not (tmp_path / "denied").exists()
    path.chmod(0o600)
    assert workspace.run(raw, actor, "one") == expected


def test_stale_handle_cannot_authorize_after_key_change(setup):
    workspace, raw, actor, _ = setup
    workspace.run(raw, actor, "one")
    key = workspace.root / "audit.key"
    key.write_text("11" * 32)
    with pytest.raises(ValueError):
        workspace.list(actor)


def test_mutable_lists_cannot_expand_signed_grants(setup, tmp_path):
    workspace, _, actor, _ = setup
    policy = copy.deepcopy(workspace.policy_raw)
    policy["permissions"] = ["run"]
    limited = Workspace.initialize(tmp_path / "limited", policy, clock=lambda: NOW)
    limited.policy.permissions.append("read")
    with pytest.raises(ValueError):
        limited.list(actor)


def test_duplicate_policy_key_fails_even_if_last_value_is_signed(setup):
    workspace, _, actor, _ = setup
    path = workspace.root / "policy.json"
    path.write_text('{"permissions":[],' + path.read_text()[1:])
    with pytest.raises(ValueError):
        workspace.list(actor)


def test_policy_symlink_denied_after_open(setup, tmp_path):
    workspace, _, actor, _ = setup
    policy = workspace.root / "policy.json"
    moved = policy.rename(tmp_path / "copy")
    policy.symlink_to(moved)
    with pytest.raises(ValueError):
        workspace.list(actor)


def test_restore_reads_verified_copy_even_if_backup_replaced(setup, tmp_path, monkeypatch):
    workspace, raw, actor, _ = setup
    expected = workspace.run(raw, actor, "original")
    backup = tmp_path / "external"
    workspace.backup(actor, backup)
    original_connect = sqlite3.connect
    replaced = []

    def swap_at_open(path, *args, **kwargs):
        if "mode=ro" in str(path):
            (backup / "runs.sqlite").write_bytes(b"replaced")
            replaced.append(True)
        return original_connect(path, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", swap_at_open)
    workspace.restore(actor, backup, acknowledge_rollback=True)
    assert replaced
    assert workspace.run(raw, actor, "original") == expected
    assert not list(workspace.root.glob(".restore-*"))


def test_restore_preserves_state_on_duplicate_manifest(setup, tmp_path):
    workspace, raw, actor, _ = setup
    expected = workspace.run(raw, actor, "original")
    backup = tmp_path / "external"
    workspace.backup(actor, backup)
    path = backup / "manifest.json"
    path.write_text('{"project_id":"wrong",' + path.read_text()[1:])
    with pytest.raises(ValueError):
        workspace.restore(actor, backup, acknowledge_rollback=True)
    assert workspace.run(raw, actor, "original") == expected
    assert not list(workspace.root.glob(".restore-*"))
