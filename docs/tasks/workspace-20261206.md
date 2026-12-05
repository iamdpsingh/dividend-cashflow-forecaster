# Task: standalone durable research workspace

Input: existing project-owned strict core request/policy/result contracts and original synthetic examples. Output: separate workspace-policy v1, local library/CLI, durable signed receipts, private state, retry/history/export, retention and verified backup/restore. Adopt independent MIT infrastructure; preserve each domain engine and original core schemas.

Files: workspace.py, test_workspace.py, scripts/pyproject entry point, example workspace policy and operational/acceptance docs. No shared writable state, remote IAM, external providers or live trading. Trust local operator/policy/key/UTC clock. Denied permission, integrity failure, stale/expired or missing state rejects before serving results. Failed run/restore must not partially post a result.

Acceptance: reopen/idempotency and actor/input conflicts; rights/clock validation before cache; signed policy/result/metadata/audit tampering; private modes/symlinks; expiry/tombstones; storage/size budgets; backup hashes/key/policy binding; corrupt restore leaves live state; explicit rollback acknowledgement and actual CLI round trip. Keep full domain/production gaps open. Record exact commands and source hashes under release evidence.
