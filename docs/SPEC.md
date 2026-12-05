# MDP-07 v0.1 contract and release boundaries

## Implemented scope

Independent Python 3.12/3.13 package, JSON CLI, Markdown research report, five exported JSON Schemas, synthetic source/policy manifests and deterministic domain calculations with source references. Inputs are normalized source records. The release is an offline research core; full advanced standalone-product acceptance remains open.

## Source assessment and deliberate ownership

Inspected central revision: `9606f8652102cf706b12ec5667fd9267082763e0`. Relevant exports: `platform_portfolio.engine.analyze`. Inspected pyproject metadata, engine and relevant source tests/examples. No existing code was imported or silently synchronized. The existing actual-dividend cash command is not a declaration/estimate calendar. New forecasts remain outside the cash ledger; actual entitlement, historical provider declarations and payment reconciliation remain open.

Decision: extend the capability through an independently maintained application here. Existing 01-83 identities and canonical state ownership stay unchanged. Lightweight standalone math is tested against independent expected cases; compatible future domain adapters must explicitly map and test semantics rather than assume identical contracts. No absolute developer imports or shared writable databases.

## Boundary and failure semantics

`mdp-request-v1`: dataset ID, aware UTC cutoff, SYSTEM_KNOWN/PUBLIC_HISTORY mode, records and domain options. Records carry unique source ID, separate public/capture times, rights classification, archived-publication assertion and SHA-256 of the normalized payload. These are operator/source assertions, not verified raw capture receipts. The stateless engine neither invents nor backdates capture timestamps. Replay is pure recomputation over eligible evidence; there is no mutable data store to recover.

`mdp-policy-v1`: separate host-trusted policy contains one principal, allowed source IDs and allowed synthetic/licensed rights. The policy cannot come from retrieved content. Host CLI identity is not a remote authentication provider. Unknown rights/integrity or empty eligible evidence rejects. A denied record is excluded before domain parsing and aggregation. An earlier cutoff excludes later captures; PUBLIC_HISTORY admits those only with an explicit archived-publication assertion. This assertion still needs external evidence qualification.

`mdp-result-v1`: project/version, deterministic run ID bound to input/policy/principal, input/policy/output hashes, actual generated-at time, cutoff/mode, admitted source IDs, warnings and domain data. Generation time changes on rerun; run ID and data/output hashes do not. Hashes establish byte consistency, not source truth or resistance to a hostile host. Output payloads are research results, never order/ledger commands. JSON errors are redacted and use exit 2; valid output uses exit 0. No cache can cross identities because there is no cache.

Limits: 2 MB request/policy file each, 4,000 source records maximum, 34 significant input decimal digits / absolute lexical exponent at most 18 and magnitude at most 1e18; domain counts are further bounded in payload schemas. Monetary calculations use a local 60-digit Decimal context, which may round repeating quantities. Correlations use binary64 with declared 1e-12 absolute reference tolerance. Inputs reject financial floats, NaN/Infinity, duplicate keys, extra fields, naive/non-UTC timestamps and incompatible units. Result JSON is capped at 8 MB; consumers impose time/output budgets. The policy and host/clock owner are trusted; no isolated code sandbox, remote attestation, provider authentication or cryptographic authorship is implied.

## Reproduction

```sh
uv sync --locked --python 3.12
uv run --locked arthaventure-dividend-cashflow-forecaster run --file examples/request.json --policy examples/policy.json --principal researcher
uv run --locked arthaventure-dividend-cashflow-forecaster run --file examples/request.json --policy examples/policy.json --principal researcher --format markdown
uv run --locked arthaventure-dividend-cashflow-forecaster schema --kind payload
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest --cov=av_dividend_cashflow_forecaster --cov-report=term-missing --cov-fail-under=90
uv build --no-build-isolation
uv export --locked --format requirements.txt --no-emit-project --all-groups --output-file /tmp/arthaventure-dividend-cashflow-forecaster-requirements.txt
uv run --locked pip-audit --disable-pip --require-hashes -r /tmp/arthaventure-dividend-cashflow-forecaster-requirements.txt --progress-spinner off
```

Use an isolated `UV_PROJECT_ENVIRONMENT` for the Python 3.13 matrix. CI definitions pin official checkout/setup-uv action commits, use read-only repository permission and repeat offline functional tests plus separately network-dependent dependency audits. The CI file exists locally; no hosted CI run is claimed until the project has a remote and actual run evidence.

## Advanced product roadmap and completion gates

1. Provider/capture layer: qualified primary-source or licensed adapters, source-specific global throttles, bounded retries/backoff, immutable raw capture, per-field timestamps, coverage and schema-drift quarantine. Recorded-fixture CI must remain offline; live source checks are separately rights-checked and labeled.
2. Durable research data: typed Arrow/Parquet snapshots where measured volumes justify them, immutable versioned manifests and lineage, storage permissions/retention, source revision reconciliation, idempotent checkpoints and demonstrated restore. Use DuckDB/Polars for measured analytical workloads, not as mandatory dependencies of small deterministic cores.
3. Domain expansion: complete raw-input support and independent evaluations for the original README acceptance requirements; the project-specific open capabilities above remain tracked. Predeclare statistical/model thresholds, temporal splits and conventional baselines; retain negative cases and all trials. Supplied model probabilities are never presented as executed inference.
4. Usable application: typed service boundary and accessible keyboard/mobile research UI with source drill-down, cutoff/freshness warnings, proper charts and export. Add API identity/entitlements and cache isolation before multi-user deployment. The initial Markdown/JSON reports do not close full UI acceptance.
5. Operations: workload-specific performance/latency/cost targets, observed benchmarks on declared hardware/data sizes, structured redacted logs/traces, dependency/SBOM review and CI provenance, packaging/install checks, incident/backup/restore drills and deployment decisions. No production/security/scale certification follows from passing local tests.
6. Combined platform: pin a tested release in financial-platform-context, validate actual producer-to-consumer contracts and map source identity, currency/unit/time/rights semantics for each owning domain. An eight-result research bundle is the initial verified boundary, not all-83 end-to-end completion. ArthaVenture integrates through its own explicit implementation task and retains deterministic execution/risk authority.
