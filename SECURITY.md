# Security policy

This is a portfolio platform built on the public Kaggle AMEX Default Prediction data; it processes no real customer
data. It is nevertheless secured as a production credit-risk service would be, and reports are taken seriously.

## Supported versions
| Version | Supported |
|---|---|
| 1.x (main) | ✅ security fixes |
| anything before the 2026-12-29 upgrade | ❌ - upgrade to main |

## Reporting a vulnerability
Please **do not open a public issue**. Use GitHub's private reporting: **Security → Report a vulnerability** on this
repository. You will get an acknowledgement within 5 working days and a fix or a documented decision within 30 days.

## What protects this platform
| Layer | Control |
|---|---|
| Code | CodeQL on every push and pull request (`codeql.yml`) and weekly; black/isort/flake8/mypy; pre-commit hooks |
| Dependencies | pip-audit on every requirements file (platform, operations, each problem's notebook environment and each service image), weekly; grouped monthly Dependabot for pip, GitHub Actions and the base images; dependency review on pull requests |
| Attack testing | OWASP ZAP API scan of running services on every pull request; High findings fail the build |
| Repository | Trivy scan for vulnerabilities, secrets and misconfiguration; OpenSSF Scorecard; third-party actions pinned by commit |
| Models and policies | SHA-256 fingerprint verified **before** any pickle/joblib model or frozen policy is opened (`shared/riskiq_gateway.py`); a mismatch is refused, the service starts degraded (`/ready` 503) and the `ArtifactIntegrityFailure` alert fires. Problems 1-2's mounted champion model must be fingerprinted too |
| Container | base image pinned by digest; non-root uid/gid 10001; read-only root filesystem; all Linux capabilities dropped; seccomp RuntimeDefault; one Uvicorn worker per container |
| Supply chain | every release image signed keylessly with Sigstore cosign and verified in the same run; SLSA build provenance; SBOM attached; Kubernetes bundles pinned to the image digests; Kyverno admission policy admits only images signed by the release workflow |
| Runtime | named, rotatable `X-API-Key` keys per client (constant-time comparison, fail-closed when none is configured; no published fallback key); Problem 7: OAuth2 client credentials + short-lived JWT, no published fallback signing secret; per-client rate limit (429 with Retry-After) plus 100 requests/s at the ingress; request-size (413) and batch (413) limits; security headers incl. Cross-Origin-Resource-Policy; TLS at the ingress; default-deny NetworkPolicy (ingress and egress) |
| Data and logs | raw data and per-customer files never committed; JSON logs carry request ids, routes, status and timings - never feature values, client names or anything derived from the key configuration; error responses carry sanitised reasons only |

Incident handling for each alert, key rotation and rollback: [docs/RUNBOOK.md](docs/RUNBOOK.md).

## Accepted advisories
Advisories with **no fixed release** that were assessed and accepted. Each is ignored by name only (`.trivyignore`,
`pip-audit --ignore-vuln`) and re-checked whenever Dependabot proposes an upgrade.

| Advisory | Package | Why it does not apply here | Reviewed |
|---|---|---|---|
| CVE-2026-92786 | lightgbm 4.7.0 | Needs a crafted model file. LightGBM is only a screened challenger in Problem 1's notebooks; it is in no service image and never loads an outside model file. | 2026-12-29 |
| CVE-2026-137940 | pillow 13.0.0 (indirect, via matplotlib) | Needs `ImageMath` on a crafted image. No service reads images; the report notebooks only write charts they drew themselves. | 2026-12-29 |
