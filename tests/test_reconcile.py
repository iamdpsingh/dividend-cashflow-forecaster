import json
import sys
from copy import deepcopy
from datetime import UTC, datetime

import pytest

from dividend_cashflow_forecaster.boundary import digest
from dividend_cashflow_forecaster.reconcile import main, reconcile

NOW = datetime(2026, 12, 5, tzinfo=UTC)


def inputs(sample, policy):
    sample["as_of"] = "2026-09-01T00:00:00Z"
    sample["records"][0].update(
        published_at="2026-08-31T00:00:00Z", captured_at="2026-08-31T00:00:00Z"
    )
    row = deepcopy(sample["records"][0])
    row.update(
        source_id="cash-1", published_at="2026-09-11T00:00:00Z", captured_at="2026-09-11T00:00:00Z"
    )
    row["payload"] = {
        "payment_id": "one",
        "event_id": "ordinary-1",
        "instrument": "SYNTHETIC",
        "currency": "USD",
        "paid_date": "2026-09-10",
        "gross_amount": "91.00",
    }
    row["payload_sha256"] = digest(row["payload"])
    cash = {
        **sample,
        "dataset_id": "synthetic-cash",
        "as_of": "2026-09-12T00:00:00Z",
        "options": {},
        "records": [row],
    }
    policy["permitted_sources"].append(row["source_id"])
    return sample, cash, policy


def test_exact_cash_match_and_deduplication(sample, policy):
    forecast, cash, policy = inputs(sample, policy)
    duplicate = {**cash["records"][0], "source_id": "repeated-cash"}
    cash["records"].append(duplicate)
    policy["permitted_sources"].append(duplicate["source_id"])
    out = reconcile(forecast, cash, policy, "researcher", now=NOW)
    assert out["rows"][0]["status"] == "MATCH"
    assert out["rows"][0]["observed_gross"] == "91.00"
    assert out["duplicate_payment_sources"] == ["repeated-cash"]
    assert out["unmatched_estimate_count"] > 0
    duplicate["payload"] = {**duplicate["payload"], "gross_amount": "45"}
    duplicate["payload_sha256"] = digest(duplicate["payload"])
    with pytest.raises(ValueError, match="Conflicting"):
        reconcile(forecast, cash, policy, "researcher", now=NOW)


def test_missing_or_wrong_currency_is_never_zero_filled(sample, policy):
    forecast, cash, policy = inputs(sample, policy)
    item = cash["records"][0]
    item["payload"]["currency"] = "EUR"
    item["payload_sha256"] = digest(item["payload"])
    out = reconcile(forecast, cash, policy, "researcher", now=NOW)
    assert out["rows"][0]["status"] == "NOT_OBSERVED"
    assert out["rows"][0]["observed_gross"] is None
    assert out["unmatched_payment_sources"] == ["cash-1"]
    item["payload"]["paid_date"] = "2026-10-01"
    item["payload_sha256"] = digest(item["payload"])
    with pytest.raises(ValueError, match="precede"):
        reconcile(forecast, cash, policy, "researcher", now=NOW)


def test_cli_exact_difference_and_policy_denial(sample, policy, tmp_path, monkeypatch, capsys):
    forecast, cash, policy = inputs(sample, policy)
    item = cash["records"][0]
    item["payload"]["gross_amount"] = "90.90"
    item["payload_sha256"] = digest(item["payload"])
    args = ["reconcile", "--principal", "researcher"]
    for name, obj in (("forecast", forecast), ("cash", cash), ("policy", policy)):
        path = tmp_path / name
        path.write_text(json.dumps(obj))
        args.extend(["--" + name, str(path)])
    monkeypatch.setattr(sys, "argv", args)
    assert main() == 0
    out = json.loads(capsys.readouterr().out)
    assert out["rows"][0]["observed_minus_forecast"] == "-0.10"
    policy["permitted_sources"].remove("cash-1")
    (tmp_path / "policy").write_text(json.dumps(policy))
    assert main() == 2
    assert not capsys.readouterr().out
