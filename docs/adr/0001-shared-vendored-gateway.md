# 0001 - One shared gateway, vendored into each service

- Status: accepted · Date: 2026-12-29

## Context
The 14 services each carried a duplicated copy of the same API-key block plus slowapi rate limiting; Problem 7 alone
had metrics. Copies drift, and controls (headers, request ids, integrity, readiness) were missing everywhere.

## Decision
All controls live in `shared/riskiq_gateway.py`. Each service keeps a self-contained Docker build context, so
`scripts/sync_gateway.py` copies the file byte-for-byte beside every service module; CI and a pre-commit hook fail
if any copy differs (`--check`).

## Consequences
One place to change and test a control (`shared/tests/test_gateway.py`, `tests/test_platform_security.py` runs
every control against all 14 services). Changing the gateway needs one sync command.
