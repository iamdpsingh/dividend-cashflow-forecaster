import copy
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from av_dividend_cashflow_forecaster.boundary import digest, execute


def calculate(sample, policy):
    for record in sample["records"]:
        record["payload_sha256"] = digest(record["payload"])
    return execute(sample, policy, "researcher", now=datetime(2026, 12, 5, 12, tzinfo=UTC))["data"]


def test_exact_cash_in_payable_month_and_forecast_separate(sample, policy):
    d = calculate(sample, policy)
    declared = next(r for r in d["cashflows"] if r["status"] == "declared")
    assert declared["month"] == "2026-09" and Decimal(declared["amount"]) == 91
    august = next(r for r in d["monthly_totals"] if r["month"] == "2026-08")
    assert Decimal(august["declared"]) == 0
    assert any(r["status"] == "estimated" and r["month"] == "2026-12" for r in d["cashflows"])


def test_special_dividend_does_not_set_regular_estimates(sample, policy):
    sample["records"][0]["payload"]["special"] = True
    assert all(r["status"] == "declared" for r in calculate(sample, policy)["cashflows"])


def test_missing_payable_is_unknown_not_ex_month(sample, policy):
    sample["records"][0]["payload"]["payable_date"] = None
    d = calculate(sample, policy)
    assert d["cashflows"] == [] and len(d["unknown_payable_dates"]) == 1


def test_declaration_replaces_estimate_without_double_count(sample, policy):
    extra = copy.deepcopy(sample["records"][0])
    extra["source_id"] = "new-declaration"
    extra["payload"].update(
        event_id="ordinary-2",
        declaration_date="2026-11-20",
        ex_date="2026-12-01",
        record_date="2026-12-01",
        payable_date="2026-12-12",
        amount_per_share="1.00",
    )
    extra["published_at"] = extra["captured_at"] = "2026-11-20T00:00:00Z"
    sample["records"].append(extra)
    policy["permitted_sources"].append("new-declaration")
    rows = [r for r in calculate(sample, policy)["cashflows"] if r["month"] == "2026-12"]
    assert len(rows) == 1 and rows[0]["status"] == "declared" and Decimal(rows[0]["amount"]) == 100


def test_revision_preserves_old_cutoff(sample, policy):
    before = calculate(sample, policy)
    extra = copy.deepcopy(sample["records"][0])
    extra["source_id"] = "revision"
    extra["payload"].update(revision=2, amount_per_share="1.00")
    extra["published_at"] = extra["captured_at"] = "2026-11-20T00:00:00Z"
    sample["records"].append(extra)
    policy["permitted_sources"].append("revision")
    assert (
        Decimal(
            next(r for r in calculate(sample, policy)["cashflows"] if r["status"] == "declared")[
                "amount"
            ]
        )
        == 100
    )
    sample["as_of"] = "2026-11-10T00:00:00Z"
    assert calculate(sample, policy) == before


@pytest.mark.parametrize(
    "field,value",
    [("months", 0), ("regular_cadence_months", {"SYNTHETIC": 0}), ("start", "2026-07-02")],
)
def test_invalid_forecast_policy_rejected(sample, policy, field, value):
    sample["options"][field] = value
    with pytest.raises(ValueError):
        calculate(sample, policy)
