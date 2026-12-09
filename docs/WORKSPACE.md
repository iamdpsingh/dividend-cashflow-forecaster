# Private standalone research workspace

Adopted local interface, 2026-12-06. This project owns its state and can run without any sibling checkout or platform service. MIT infrastructure is maintained independently in each repository; source similarity does not create a shared writable database or hidden runtime dependency.

## Quick start

```sh
uv sync --locked --python 3.12
uv run --locked dividend-cashflow-forecaster-workspace --root .local/research init --policy examples/workspace-policy.json
uv run --locked dividend-cashflow-forecaster-workspace --root .local/research run --file examples/request.json --principal researcher --operation-key research-001
uv run --locked dividend-cashflow-forecaster-workspace --root .local/research list --principal researcher
uv run --locked dividend-cashflow-forecaster-workspace --root .local/research export --principal researcher --operation-key research-001
uv run --locked dividend-cashflow-forecaster-workspace --root .local/research verify --principal researcher
uv run --locked dividend-cashflow-forecaster-workspace --root .local/research backup --principal researcher --directory .local/backup-001
uv run --locked dividend-cashflow-forecaster-workspace --root .local/research restore --principal researcher --directory .local/backup-001 --acknowledge-rollback
uv run --locked dividend-cashflow-forecaster-workspace --root .local/research purge --principal researcher
```

Initialization requires a NEW directory. Repeated run with the same operation key and identical actor/input returns the existing unexpired result; changed input or a purged key rejects. Errors return exit 2 without printing supplied financial records or credentials. The stateless run/Markdown report and Python `execute` interface remain available. Export prints JSON to stdout: choose a private destination and observe source retention/redistribution terms.

## Contracts and controls

`fintech-workspace-policy-v1` wraps the project's existing core policy without changing that contract. Set explicit run/read/export/backup/restore/purge permissions, a source-storage rights basis, retention days and storage budget BEFORE initialization. The example permits only original synthetic research; operator-verified storage rights require an actual independent review, not a self-declared license. Signed policy changes require a separately implemented versioned migration; editing policy bytes invalidates the workspace.

Directory/file modes are 0700/0600. A project-specific signed identity, random 256-bit local audit key, SQLite transactions, input/result SHA-256 and chained HMAC receipts bind results to the actor, policy, project and operation. Source rights/cutoffs/hashes are checked before returning cached runs. Unknown permission, missing database, symlink, unexpected schema objects, corrupt result/metadata/audit and expired result fail closed. Maximum 1,000 durable receipts, 2 MB request and 8 MB result bounds supplement the configured database quota. The quota is an admission bound, not an operating-system disk allocation guarantee.

No raw input payload is stored; normalized result content and provenance hashes can still contain sensitive information. Retention hides expired results; explicit purge clears result content while keeping minimal signed receipts for accounting/idempotency. Logical deletion/SQLite secure_delete is not certified SSD, host snapshot or backup erasure. Protect and expire exported copies/backups independently.

## Recovery and trust limits

Backup uses a consistent SQLite snapshot and signed manifest with database hash, key fingerprint, policy and audit checkpoint. It deliberately excludes the audit key: retain that original key securely and separately. Restore requires the original project/key/policy, a valid snapshot, and explicit acknowledgement that newer state will be discarded; validation precedes one atomic replacement transaction. Corrupt backup rejection preserves live state. Backups are private but unencrypted; use host disk encryption and an approved secrets/backup system for real sensitive deployments.

This is local trusted-host research tooling. The operator controls CLI principal, policy, key and UTC system clock; it is not remote authentication, hostile-host protection or anti-rollback hardware. An HMAC chain detects modifications relative to its trusted key/checkpoint, but cannot independently detect replacement by a complete old signed database. Retain external backup checkpoints to detect that situation. Restore is an explicit privileged rollback, not model activation. Production multi-user IAM, external append-only anchoring, key rotation, encrypted backup, cross-host concurrency, crash/power-loss and deployment/load qualification remain open. No live trading capability is added.

## Verification

See [current release evidence](FINTECH_ACCEPTANCE.md). Functional tests cover reopen/idempotency, actor denial, signed policy mutation, result/metadata/audit tampering, missing/symlink databases, expiry/purge, quota failure and corrupt-backup recovery. The README's broader domain and full standalone requirements remain required.


## Revalidating an open workspace

Every protected action must still match the signed workspace identity, private file modes, key and policy at open time. This includes cached runs and backups. Changes to nested permission lists are rejected even though Python allows those lists to be mutated. A policy document with repeated keys is ambiguous and must be rejected.

If authorization fails, stop using that handle. Inspect ownership and private permissions (0700 directory, 0600 files), check the original key and signed identity against trusted operator records, then reopen. Never regenerate a missing key to access old data. Run `uv run --locked pytest tests/test_workspace.py` with synthetic fixtures to exercise denial and recovery. These checks assume a trusted local operator and cannot prevent a hostile process racing filesystem operations.

## Restore storage and failure behavior

Allow free space for one additional snapshot and the live SQLite rollback journal. Restore streams the signed database into a private temporary directory, checks the byte limit and SHA-256 during the copy, and reads only that verified copy. External journal and WAL files are ignored. Validation precedes the live transaction. A failed copy or hash check leaves the live database intact. Normal exits remove staging files. After a process crash, stop other operators and inspect any residual `.restore-*` directories as sensitive data before deleting abandoned copies. A valid older backup still requires explicit rollback acknowledgment.
