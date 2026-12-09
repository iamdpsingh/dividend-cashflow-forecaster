# Dividend Cashflow Forecaster decimal precision

The research SDK accepts decimal strings with absolute value at most 10¹⁸, at most 34 significant digits and absolute exponent at most 18. The boundary must reject excess magnitude on either side before rounding. A caller can change its own decimal precision, rounding and traps without changing the research result.

## Reproduce the regression

On the previous revision, the value `1000000000000000000.000000000000001` passed because Python rounded its absolute value to 28 significant digits during comparison. The boundary now compares the exact magnitude. The analysis runs in a fresh decimal context with the engine's existing precision and half-even rounding. No persisted values are rewritten. Revalidate archived source inputs before relying on historical results near the limit.

Run `uv run --locked pytest tests/test_boundary.py -k decimal` to check both signs, the inclusive limit and the complete synthetic example under a hostile caller context. Run `uv run --locked pytest` for the full suite.

## Remaining domain work

Qualify free declared dividend/corporate-action capture, record/payment conventions and independently reconciled forecast/actual cash flows.
