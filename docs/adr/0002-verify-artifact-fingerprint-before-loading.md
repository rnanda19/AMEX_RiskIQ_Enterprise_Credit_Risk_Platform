# 0002 - Verify every model and policy fingerprint before loading it

- Status: accepted · Date: 2026-12-29

## Context
Problems 1, 2, 5, 6 and 9 load joblib pickles; opening a pickle can run code. Every other service makes decisions
from a frozen JSON policy; a silently edited policy changes every decision.

## Decision
Every artifact ships with `<file>.sha256`. The gateway hashes the file and opens it only on a match (or a match with
an explicit `*_SHA256` variable). Pickles without a fingerprint are refused unless `AMEX_ALLOW_UNVERIFIED_MODEL=1`
(development only). A refusal starts the service degraded: `/ready` 503, `amex_artifacts_loaded 0`,
`amex_artifact_integrity_failures_total` counted, the `ArtifactIntegrityFailure` alert fires.

## Consequences
A reviewed artifact change must be re-fingerprinted in the same pull request (`scripts/fingerprint_artifacts.py`;
CI `--check`). `.gitattributes` keeps fingerprinted files byte-identical on every checkout.
