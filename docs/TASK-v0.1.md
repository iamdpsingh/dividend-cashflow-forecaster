# MDP-07 implementation brief - v0.1 offline research core

State: DONE for bounded v0.1 offline core; full project remains IN PROGRESS. Authorized by the user's 2026-12-05 request to start all eight advanced independent projects and update financial-platform-context for combined use.

## Bounded release

Implement Plan twelve months of portfolio income while separating declared payments from estimates. as an independently installable Python package, JSON CLI and human-readable research report. Strict versioned records, trusted local policy, permission/knowledge filtering before domain calculations, exact decimals, reproducible manifests, synthetic examples, exported JSON Schemas, locked dependencies and Python 3.12/3.13 tests are required. Full-project acceptance remains open: provider/model qualification, browser UI, durable capture/revision storage, deployment and performance/recovery operations are subsequent milestones, not deleted requirements.

## Source and placement

The canonical implementation of this new application belongs in this separate repository; related original IDs: [51, 25, 68, 72]. Inspected source: financial-platform-context `9606f8652102cf706b12ec5667fd9267082763e0`; ArthaVenture references retain their older deliberate pins. Source pyproject, engine, relevant examples/tests and documented boundaries inform the gap decision. No existing package is imported through a host absolute path. Existing canonical ledgers and pricing/risk engines remain owners; the new stateless normalized-record workflows own no execution or ledger state. Reuse is through explicit future versioned boundaries; do not copy legacy financial implementations blindly.

## Inputs, outputs and trust

`mdp-request-v1` carries source records, cutoff/mode and domain options. Each record has publication/capture timestamps, SHA-256 of its normalized payload and declared rights. A separate host-trusted policy and CLI principal control source admission. The CLI is local research software, not an authentication server; host/operator assertions and supplied timestamps are trusted. PUBLIC_HISTORY requires explicit archived-publication evidence. No capture operation or backdating API is provided.

`mdp-result-v1` returns only admitted sources, exact string-valued money, eligible calculations, hashes, deterministic run ID, actual generation time and warnings. Unknown permissions/rights, hash failures, unsupported versions, duplicate keys, malformed/nonfinite/oversized input fail closed. No HTTP calls, tool execution, private databases or live orders.

## Observable acceptance and files

Implement documented project-specific cases from README plus shared authorization, temporal boundary, late-capture, integrity, schema, bad-input and deterministic replay checks. Files: `src/`, `tests/`, `examples/`, `schemas/`, pyproject/lock, CI, license, README and evidence. Preserve prior scope; initial normalized inputs are not claims of raw-provider/model support.

## Gates and handoff

Run `uv sync --locked --python 3.12`, `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked pytest --cov --cov-report=term-missing`, installed CLI/schema/example/report smoke and `uv build --no-build-isolation`. Repeat tests with Python 3.13 in an isolated Work-volume environment. Audit the resolved dependencies separately; record failures without hiding them. Central registry receives tested local commits and a real subprocess consumer receipt, without importing this new code into components/ or changing IDs 01-83.
