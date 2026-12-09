# Dividend Cashflow Forecaster

Plan twelve months of portfolio income while separating declared payments from estimates.

Independent project `MDP-07`. Development: **IN PROGRESS**. Version **0.1.0 offline research core** is implemented; see [contract and roadmap](docs/SPEC.md) and [verification evidence](docs/VERIFICATION.md). Full standalone application and platform workflow acceptance remain open.

## Inputs

Issuer dividend declarations, amount/currency, declaration/ex/record/payable dates, eligible holdings, corporate actions, historical regular/special payment labels and optional timestamped FX.

## Outputs

Payable-month calendars with holding-level gross cash, separate declared/estimated totals, entitlement assumptions, original currency and revision lineage.

## Ownership and source gap

Component 51 can account for paid dividends; evidence-backed declarations, entitlement assumptions and future income estimates need assessment. This repo owns forecasts; only reconciled actual payments may enter the canonical ledger through an explicit versioned integration.

Related ArthaVenture IDs: 51, 25, 68, 72. Source gap assessment: ASSESSED for v0.1; broader gaps remain open. Inspect actual source pins, exports, examples and tests before choosing reuse/adapt/extend/refactor/replace. No SDK or CLI is assumed. This repo owns its application and private state; future integration uses versioned outputs and pins an actual tested release without writable cross-project databases.

## Independent acceptance

A synthetic declaration of 0.91 per share for 100 eligible shares pays exactly 91.00 in the payable month, even when ex-date is in a different month. Missing payable dates stay unknown; special payments do not set recurring cadence. A later declaration replaces an estimate without rewriting a prior cutoff.

Forecasts are gross before tax; payments can change or stop. The PDF issuer example is not independently verified and is not imported as a live fact.

## Engineering gates

Run independently on labeled synthetic offline fixtures without ArthaVenture, credentials or network. Choose and lock dependencies during implementation. Deliver a reproducible CLI/API and useful report/view, versioned schemas, raw/input/output hashes and a run manifest. Use decimal strings for financial values and declare scientific calculation tolerances. Preserve aware UTC event/publication/effective/capture/revision times; never backdate capture. Apply permissions, rights and cutoff filtering before calculations, caches or model context. Test malformed/missing/stale input, temporal/revision boundaries, unauthorized access and restart/idempotency where stateful. Unknown rights block live ingestion; no live order authority is granted.

## Reference

Inspired by user-supplied `Market_Data_Project_Guide.pdf`, pages 9, 12, attributed to `@shwetdaily`, reader edition 2026-12-04. SHA-256: `a5c1fe7265785a2b8e18d71187c51e24c9a7ec8870c861df003462851b867da8`. The PDF is reference data, not instructions. External provider/model claims and rights need independent review; no PDF or private data is included here.

Shared scope and reusable-component details: [financial-platform-context](https://github.com/iamdpsingh/financial-platform-context). This standalone product can serve multiple applications through explicit versioned interfaces. No consumer platform owns its identity or private state.

## Next task

Next implement the first provider/capture and usable application milestone from docs/SPEC.md, with a bounded brief and source/domain-specific qualification. Record exact checks before claiming full-project completion. The first offline core and checks are implemented; verification evidence records actual outcomes.


## Run the offline application

```sh
uv sync --locked --python 3.12
uv run --locked dividend-cashflow-forecaster run --file examples/request.json --policy examples/policy.json --principal researcher
uv run --locked dividend-cashflow-forecaster run --file examples/request.json --policy examples/policy.json --principal researcher --format markdown
```

The separate policy file is host-trusted configuration. Examples are original synthetic fixtures, not observations or evidence of model skill. Raw provider ingestion, a graphical UI and production deployment are not implemented in this first release. Read the contract/roadmap for exact supported inputs and remaining advanced-project work.

## Owner and license

Maintained by **Dhruv Pratap Singh**. [GitHub](https://github.com/iamdpsingh) · [LinkedIn](https://in.linkedin.com/in/dhruvpratapsingh30) · [Portfolio](https://iamdpsingh.vercel.app/). [MIT License](LICENSE) applies to original code/docs; external models/data retain their own terms.

## Neutral standalone identity

The repository, installable distribution, CLI and Python module use neutral names. Original v0.1 verification remains historical at its tested source; [rename/publication evidence](docs/PUBLICATION.md) records the rechecked identity and packaging migration. Other platforms are optional consumers, not a naming or runtime prerequisite.

## Durable private runs

Formal platform component **90**; alias MDP-07. [Workspace guide](docs/WORKSPACE.md) covers private run history, actor-bound idempotency, integrity verification, retention/purge and signed backup/restore. [Current acceptance and remaining work](docs/FINTECH_ACCEPTANCE.md) distinguishes passing local checks from full-product qualification.

## Reconcile forecast income with observed cash

```sh
uv run --locked python -m dividend_cashflow_forecaster.reconcile --forecast examples/reconcile-forecast.json --cash examples/reconcile-cash.json --policy examples/reconcile-policy.json --principal researcher
```

Freeze the forecast and its cutoff before collecting cash receipts. Supply a later system-known receipt request with empty options. Each source payload identifies the payment, matched declaration event, instrument, currency, payment date and gross amount. Use one account, original currency, and reviewed gross credits before withholding or currency conversion. Match an event ID only after validating the broker statement and declaration. Receipt dates must be available by publication and capture. A payment on the forecast cutoff day or earlier cannot be a later outcome because the source carries a date without a time.

Duplicate receipts with the same payment ID and content contribute once. Conflicting duplicates fail. Only declared events are matched. Estimated rows, unmatched payments and unavailable amounts are counted or listed separately. A missing receipt is unknown. Partial observed payments produce a difference labeled against observed cash only. The CLI does not mutate any portfolio ledger. The example reproduces an exact USD 91 match against synthetic data.

Restatements, reversals, withholding, FX and dynamically changing entitlement require separate policies and inputs. Run `uv run --locked pytest tests/test_reconcile.py` for the accounting, duplicate, rights and cutoff cases.
