"""Payable-month cashflow, declaration revisions and explicitly estimated regular income."""

import calendar
from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import Field, model_validator

from .boundary import Currency, Day, Identifier, Model, Nonnegative, Positive

PROJECT_ID = "MDP-07"


class Dividend(Model):
    event_id: Identifier
    revision: Annotated[int, Field(ge=1, le=1000)]
    instrument: Identifier
    declaration_date: Day
    ex_date: Day | None
    record_date: Day | None
    payable_date: Day | None
    amount_per_share: Positive
    currency: Currency
    special: bool = False

    @model_validator(mode="after")
    def dates(self):
        if self.payable_date is not None and any(
            d is not None and d > self.payable_date
            for d in [self.declaration_date, self.ex_date, self.record_date]
        ):
            raise ValueError("Dividend dates after payable date")
        return self


class Options(Model):
    start: Day
    months: Annotated[int, Field(ge=1, le=24)] = 12
    constant_eligible_shares: Annotated[
        dict[Identifier, Nonnegative], Field(min_length=1, max_length=200)
    ]
    regular_cadence_months: Annotated[dict[Identifier, int], Field(max_length=200)]

    @model_validator(mode="after")
    def cadence(self):
        if self.start.day != 1 or any(
            type(v) is not int or not 1 <= v <= 12 for v in self.regular_cadence_months.values()
        ):
            raise ValueError("Month start and cadence 1-12 required")
        if not set(self.regular_cadence_months) <= set(self.constant_eligible_shares):
            raise ValueError("Cadence for unknown holding")
        return self


def payload_schema():
    return Dividend.model_json_schema()


def add_months(day, months):
    ordinal = day.year * 12 + day.month - 1 + months
    year, month = divmod(ordinal, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def analyze(records, raw_options, as_of):
    options = Options.model_validate(raw_options)
    latest = {}
    for record in records:
        d = Dividend.model_validate(record.payload)
        if d.declaration_date > min(record.published_at.date(), as_of.date()):
            raise ValueError("Declaration after disclosure")
        key = (d.instrument, d.event_id)
        prior = latest.get(key)
        if prior:
            old, source = prior
            if d.revision == old.revision and record.payload_sha256 != source.payload_sha256:
                raise ValueError("Conflicting dividend revision")
            if (
                d.revision > old.revision
                and record.published_at < source.published_at
                or d.revision < old.revision
                and record.published_at > source.published_at
            ):
                raise ValueError("Revision order conflict")
            if d.revision <= old.revision:
                continue
        latest[key] = (d, record)
    finish = add_months(options.start, options.months)
    rows = []
    unknown = []
    anchors = {}
    declared_months = set()
    for d, source in latest.values():
        if d.instrument not in options.constant_eligible_shares:
            continue
        shares = options.constant_eligible_shares[d.instrument]
        if d.payable_date is None:
            unknown.append(
                {"instrument": d.instrument, "event_id": d.event_id, "source_id": source.source_id}
            )
            continue
        month = d.payable_date.strftime("%Y-%m")
        if not d.special:
            declared_months.add((d.instrument, month))
            prior = anchors.get(d.instrument)
            if prior is not None and prior[0].currency != d.currency:
                raise ValueError("Currency changes need an explicit forecast policy")
            if prior is None or d.payable_date > prior[0].payable_date:
                anchors[d.instrument] = (d, source)
        if options.start <= d.payable_date < finish:
            rows.append(
                {
                    "instrument": d.instrument,
                    "month": month,
                    "payable_date": d.payable_date,
                    "amount": d.amount_per_share * shares,
                    "amount_per_share": d.amount_per_share,
                    "shares_assumed": shares,
                    "currency": d.currency,
                    "status": "declared",
                    "special": d.special,
                    "event_id": d.event_id,
                    "source_id": source.source_id,
                }
            )
    for instrument, cadence in options.regular_cadence_months.items():
        if instrument not in anchors:
            continue
        anchor, source = anchors[instrument]
        # Infer only a candidate month. No future ex/record date or entitlement is invented.
        step = 1
        candidate = add_months(anchor.payable_date, cadence)
        while candidate < finish:
            month = candidate.strftime("%Y-%m")
            if candidate >= options.start and (instrument, month) not in declared_months:
                shares = options.constant_eligible_shares[instrument]
                rows.append(
                    {
                        "instrument": instrument,
                        "month": month,
                        "payable_date": None,
                        "amount": anchor.amount_per_share * shares,
                        "amount_per_share": anchor.amount_per_share,
                        "shares_assumed": shares,
                        "currency": anchor.currency,
                        "status": "estimated",
                        "special": False,
                        "event_id": None,
                        "source_id": source.source_id,
                    }
                )
            step += 1
            candidate = add_months(anchor.payable_date, cadence * step)
    rows.sort(
        key=lambda r: (r["month"], r["currency"], r["instrument"], r["status"], r["event_id"] or "")
    )
    currencies = sorted(
        {d.currency for d, _ in latest.values() if d.instrument in options.constant_eligible_shares}
    )
    totals = []
    for offset in range(options.months):
        month = add_months(options.start, offset).strftime("%Y-%m")
        for currency in currencies:
            group = [r for r in rows if r["month"] == month and r["currency"] == currency]
            totals.append(
                {
                    "month": month,
                    "currency": currency,
                    "declared": sum(
                        (r["amount"] for r in group if r["status"] == "declared"), Decimal(0)
                    ),
                    "estimated": sum(
                        (r["amount"] for r in group if r["status"] == "estimated"), Decimal(0)
                    ),
                }
            )
    return {
        "cashflows": rows,
        "monthly_totals": totals,
        "unknown_payable_dates": unknown,
        "entitlement_assumption": "constant eligible shares supplied by operator; no inferred settlement eligibility",
        "basis": "gross, original currencies, before taxes and FX",
    }, [
        "Estimates use supplied cadence and latest regular declaration; dividends can change or stop.",
        "Forecasts never post cash to the portfolio ledger; actual entitlement and payment reconciliation are separate.",
    ]
