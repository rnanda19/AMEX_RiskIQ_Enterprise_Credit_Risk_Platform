# Architecture decision records

| # | Decision | Status |
|---|---|---|
| [0001](0001-shared-vendored-gateway.md) | One shared security/operations gateway, vendored byte-for-byte into each service | accepted |
| [0002](0002-verify-artifact-fingerprint-before-loading.md) | Verify every model and policy fingerprint before loading it | accepted |
| [0003](0003-saved-results-are-the-single-source.md) | README, website and reports read only the notebooks' saved results | accepted |
| [0004](0004-registry-alias-follows-production-verdict.md) | MLflow alias follows the recorded production verdict | accepted |
| [0005](0005-one-worker-per-container.md) | One Uvicorn worker per container; scale with replicas | accepted |
| [0006](0006-fail-closed-without-keys.md) | Fail closed when no API key is configured; no published fallback key | accepted |
| [0007](0007-config-driven-platform-files.md) | Generate Dockerfiles, compose, Kubernetes and Prometheus files from one service registry | accepted |
| [0008](0008-one-feed-every-format.md) | One feed per problem renders every report format (from Corporate Credit Risk IQ) | accepted |
