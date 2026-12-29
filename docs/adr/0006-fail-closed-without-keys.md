# 0006 - Fail closed without keys; no published fallback

- Status: accepted · Date: 2026-12-29

## Context
Until 2026-12-29 every service fell back to a published placeholder key, and Problem 7 signed JWTs with the same
published value when `API_KEY` was unset - anyone who read the repository could authenticate.

## Decision
No fallback exists. Without a configured key every protected endpoint answers 401 (Problem 7's `/token` answers 503).
`AMEX_ALLOW_UNAUTHENTICATED=1` opens a service explicitly for local experiments and is logged at startup.

## Consequences
Every deployment must set `API_KEY` or `AMEX_API_KEYS` (compose, Kubernetes Secret `amex-api-keys`, CI).
