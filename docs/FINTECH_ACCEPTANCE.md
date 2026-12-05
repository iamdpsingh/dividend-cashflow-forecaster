# Fintech acceptance — component 90 / MDP-07

As of 2026-12-06: full standalone product IN_PROGRESS. This repository is independent and reusable; consumer platforms do not own its state or require its name to carry a platform prefix. Existing original domain requirements remain in force.

## Adopted and checked

Offline typed domain engine, library/CLI, JSON schemas, original synthetic fixtures and hashes, independent expected-value/domain tests, permission/rights/cutoff/integrity validation, exact financial transport and labeled scientific assumptions. Private persistent research runs add signed receipts, transactional commit/reopen, actor-bound retry, explicit permissions, retention and recovery. See [workspace controls](WORKSPACE.md).

Exact current source hashes, commands, return codes, counts, coverage and package checks are recorded in `evidence/fintech-20261206/` when verification completes. Historical evidence remains attached to its original source; it is not silently attributed to current changes.

## Open acceptance gates

- Complete the full domain-specific scope in the project plan/specification, rather than treating the first core or shared workspace as full completion.
- Qualify real authorized providers/capture, revision/coverage/freshness, source storage/redistribution rights and reproducible replay.
- Run predeclared empirical model/strategy calibration and held-out comparisons where applicable. Synthetic software correctness does not establish investment performance.
- Validate richer research interfaces/accessibility as selected; current usable surface is CLI/Markdown/JSON, not a graphical application.
- Qualify real deployment, multi-user authentication, encrypted secrets/backups, measured workload/load budgets, external audit anchoring, key rotation and crash/power-loss recovery.
- Pin tested releases and execute actual semantic producer/consumer fixtures for each combined-platform workflow. Similar envelopes do not prove semantic interoperability.

## Reproduce and hand off

```sh
uv sync --locked --python 3.12
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest --cov=dividend_cashflow_forecaster --cov-report=term-missing --cov-fail-under=90
uv run --locked dividend-cashflow-forecaster run --file examples/request.json --policy examples/policy.json --principal researcher
uv build --no-build-isolation
```

Next task: implement and qualify the next domain/provider application milestone in docs/SPEC.md using an independently reviewable bounded task; preserve local workspace guarantees.

No live orders or production deployment are authorized. Do not mark full completion while these gates remain open.
