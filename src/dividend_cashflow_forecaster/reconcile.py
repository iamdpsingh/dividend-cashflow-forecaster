"""Reconcile frozen gross dividend forecasts with later admitted cash receipts."""

import argparse
import sys
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Context, Decimal, localcontext

from .boundary import (
    Currency,
    Day,
    Identifier,
    Model,
    Policy,
    Positive,
    Request,
    admitted,
    canonical,
    digest,
    execute,
    read_json,
    serial,
)


class CashReceipt(Model):
    payment_id: Identifier
    event_id: Identifier
    instrument: Identifier
    currency: Currency
    paid_date: Day
    gross_amount: Positive


def reconcile(forecast_raw, cash_raw, policy_raw, principal, *, now=None):
    clock = now or datetime.now(UTC)
    forecast = Request.model_validate(forecast_raw)
    cash = Request.model_validate(cash_raw)
    policy = Policy.model_validate(policy_raw)
    if (
        clock.tzinfo is None
        or clock.utcoffset().total_seconds()
        or not forecast.as_of <= cash.as_of <= clock
        or cash.options
        or cash.knowledge_mode != "SYSTEM_KNOWN"
    ):
        raise ValueError("Require chronological cutoffs and system-known cash receipts")
    # Filter access, rights and timestamps before decoding payment amounts.
    receipts = admitted(cash, policy, principal, clock)
    frozen = execute(forecast_raw, policy_raw, principal, now=clock)
    with localcontext(Context(prec=60)):
        grouped = defaultdict(list)
        seen = {}
        duplicates = []
        for row in receipts:
            item = CashReceipt.model_validate(row.payload)
            if item.paid_date > min(row.published_at.date(), row.captured_at.date()):
                raise ValueError("Receipt cannot precede the payment")
            previous = seen.get(item.payment_id)
            if previous is not None:
                if previous != row.payload_sha256:
                    raise ValueError("Conflicting payment ID")
                duplicates.append(row.source_id)
                continue
            seen[item.payment_id] = row.payload_sha256
            grouped[(item.instrument, item.event_id, item.currency)].append((item, row))
        rows = []
        for expected in frozen["data"]["cashflows"]:
            if expected["status"] != "declared":
                continue
            base = {
                field: expected[field]
                for field in ("instrument", "event_id", "currency", "payable_date", "source_id")
            }
            found = grouped.pop((base["instrument"], base["event_id"], base["currency"]), [])
            amount = Decimal(expected["amount"])
            if any(item.paid_date <= forecast.as_of.date() for item, _ in found):
                # Older declared events may exist in the forecast horizon, but they
                # cannot serve as later outcomes for a frozen point-in-time forecast.
                status = "PAYMENT_PRECEDES_FORECAST"
                actual = None
            elif not found:
                status = "NOT_OBSERVED"
                actual = None
            else:
                actual = sum((item.gross_amount for item, _ in found), Decimal(0))
                status = "MATCH" if actual == amount else "OBSERVED_DIFFERENCE"
            rows.append(
                {
                    **base,
                    "status": status,
                    "forecast_gross": amount,
                    "observed_gross": actual,
                    "observed_minus_forecast": None if actual is None else actual - amount,
                    "payment_sources": [row.source_id for _, row in found],
                    "payment_dates": sorted({item.paid_date for item, _ in found}),
                }
            )
        result = serial(
            {
                "schema_version": "dividend-reconciliation-v1",
                "forecast_as_of": forecast.as_of,
                "cash_as_of": cash.as_of,
                "forecast_output_sha256": frozen["output_sha256"],
                "rows": rows,
                "duplicate_payment_sources": duplicates,
                "unmatched_payment_sources": sorted(
                    row.source_id for group in grouped.values() for _, row in group
                ),
                "unmatched_estimate_count": sum(
                    r["status"] == "estimated" for r in frozen["data"]["cashflows"]
                ),
                "cash_evidence_sha256": digest([row for row in receipts]),
                "basis": "gross, original currency, one account, before withholding or FX",
                "warning": "Missing receipts are not evidence of nonpayment. Differences use only observed cash.",
            }
        )
    if len(canonical(result).encode()) > 8_000_000:
        raise ValueError("Output exceeds byte limit")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("forecast", "cash", "policy", "principal"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    try:
        print(
            canonical(
                reconcile(
                    read_json(args.forecast),
                    read_json(args.cash),
                    read_json(args.policy),
                    args.principal,
                )
            )
        )
        return 0
    except (ValueError, OSError, ArithmeticError, RecursionError):
        print(
            "Reconciliation rejected. Check the forecast, payment records and rights.",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
