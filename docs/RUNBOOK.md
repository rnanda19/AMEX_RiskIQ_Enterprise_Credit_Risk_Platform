# AMEX RiskIQ operations runbook

What to do when an alert fires, how to release, deploy, roll back, rotate keys and change a model or policy. Every
command runs from the repository root. Kubernetes namespaces: `amex-riskiq` (production) and `amex-riskiq-staging`.
Each service's Deployment is `amex-<key>-<name>` (e.g. `amex-p05-early-default`; the list is in
`scripts/platform_services.py`).

## 1. Alerts

Prometheus evaluates `deploy/observability/alerts.yml` every 15 s; Alertmanager sends them to the on-call webhook.
Every alert carries the `service` label (e.g. `p05_early_payment_default`).

| Alert | Severity | What it means | First steps |
|---|---|---|---|
| **ServiceDown** | critical | Prometheus cannot reach a service for 1 minute | `kubectl -n amex-riskiq get pods` · `describe pod` · `logs <pod> --previous`. A new version crash-looping: roll back (section 4). |
| **ArtifactsNotLoaded** | critical | The service runs but refused or could not open its model/policy; its endpoints answer 503 and `/ready` keeps it out of the Service | Search the log for `ARTIFACTS NOT LOADED` and read `reason`. `artifact file not found` on Problems 1-2/12-13: the read-only volume (`amex-champion-model` / `amex-customer-profiles`) is missing or empty. A fingerprint reason: next row. |
| **ArtifactIntegrityFailure** | critical | A model or policy does not match its SHA-256 fingerprint | **Security incident.** Do not override. Pause the rollout (`kubectl -n amex-riskiq rollout pause deployment/<name>`), roll back, keep the pod for forensics, compare the running image digest with the signed release, tell security. |
| **ServerErrors** | critical | More than 1% of a service's requests answer 5xx for 5 minutes | Look for `"level": "ERROR"` lines (`scoring failed`, `ingestion failed`) - errors are logged with the exception type only. Usually a bad deployment: roll back. |
| **LatencyAboveSLO** | warning | p95 above 50 ms for 10 minutes | Check CPU throttling (`kubectl top pods`) and the HPA (`get hpa`). For Problems 1/2/5/6, `explain=true` reason codes cost one extra batched prediction per request. |
| **EarlyWarningAlertRateDrift** | warning | Problem 7's alerted share left half-to-twice the validated 24.24% for 30 minutes | Do not change the policy. Check the upstream statement feed, then run the monitoring notebooks (`python orchestration/pipeline_flow.py --problem 1 --from 12`); raise a "Model risk finding" issue if the population has shifted. |
| **UnauthorisedRequestSpike** | warning | More than one rejected request per second | Find the source in the ingress logs. An expired client key: issue the new key. Unknown sources: block at the ingress. |
| **ClientRateLimited** | warning | One client keeps exceeding its per-client limit | `amex_rate_limited_total{client=...}` names it. A runaway job: contact the owner. Raise `AMEX_RATE_LIMIT_RPS` only for planned load. |

Request ids: every response carries `X-Request-ID` and every log line has `request_id`:
`kubectl -n amex-riskiq logs -l app.kubernetes.io/part-of=amex-riskiq --prefix | grep '<id>'`. Logs never name the
caller and never contain feature values; per-client traffic is in `amex_client_requests_total`.

**Alert destination:** put the webhook address in `deploy/observability/alertmanager/secrets/webhook-url` (Docker
Compose; git-ignored) or in the Kubernetes secret `alertmanager-webhook`. The repository never contains it.

## 2. Release

1. Merge to `main` with every check green (CI, Security, CodeQL).
2. GitHub → Releases → **Draft a new release** → tag `vX.Y.Z` on `main` → **Publish**.
3. The Release workflow builds the 14 images, signs each (Sigstore cosign, keyless), verifies the signature, attaches
   SBOM and provenance, scans each with Trivy, and publishes `amex-riskiq-k8s.yaml` and `amex-riskiq-k8s-staging.yaml`
   pinned to the image **digests**.

```bash
cosign verify ghcr.io/rnanda19/amex-riskiq-p05-early-default:X.Y.Z \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-identity-regexp '^https://github.com/rnanda19/AMEX_RiskIQ_Enterprise_Credit_Risk_Platform/.github/workflows/release.yml@refs/tags/v'
```

## 3. Deploy

The Deploy workflow runs after every successful release: **staging → smoke test of every service → production
(manual approval in the GitHub environment "production") → smoke test → automatic rollback on failure**. It skips
with a notice when the secrets below are absent. One-time setup:

| Setting | Where |
|---|---|
| `KUBE_CONFIG_STAGING`, `KUBE_CONFIG_PRODUCTION` (base64 kubeconfig) | repository secrets |
| `AMEX_SMOKE_KEY` (an API key listed in `AMEX_API_KEYS` as `smoke-test:<key>`) | repository secret |
| `STAGING_BASE_DOMAIN`, `PRODUCTION_BASE_DOMAIN` (e.g. `staging.riskiq.example.com`; services are `pNN.<domain>`) | repository variables |
| Required reviewer on environment `production` | Settings → Environments |
| Kyverno + `deploy/k8s/policies/verify-amex-riskiq-images.yaml` | each cluster, once |
| Secret `amex-api-keys`; volumes `amex-champion-model` (fingerprinted Problem 1/2 model) and `amex-customer-profiles` | each namespace |

## 4. Roll back

```bash
kubectl -n amex-riskiq rollout undo deployment/<name>
kubectl -n amex-riskiq rollout status deployment/<name>
python scripts/smoke_test.py --service <key> --url https://<key>.<domain> --key <key>
```
To go to a specific release, apply that release's `amex-riskiq-k8s.yaml`.

## 5. Rotate an API key (no downtime)

1. Add the new key next to the old one: `AMEX_API_KEYS="credit-ui:OLD,credit-ui-2027:NEW"` in secret
   `amex-api-keys`, then `kubectl -n amex-riskiq rollout restart deployment -l app.kubernetes.io/part-of=amex-riskiq`.
2. Move the client; watch `amex_client_requests_total{client="credit-ui"}` fall to zero.
3. Remove the old entry and restart again. Problem 7's JWT signing secret is `API_KEY`; rotating it invalidates
   tokens within 15 minutes (their lifetime).

## 6. Change a model or a policy

A model or policy change is a governed change, never a hot fix:
1. Re-run the owning problem's notebooks on the real data (`python orchestration/pipeline_flow.py --problem N`);
   KPI gates are never lowered to let a model pass.
2. Copy the new model/policy into the service's `src/` (or `models/`), review it, then write its fingerprint:
   `python scripts/fingerprint_artifacts.py` (Problems 1-2: `--root <mounted platform folder>`).
3. Update the saved metrics the service reports (`REAL_HOLDOUT_METRICS` in Problems 5/6; a test compares them with
   the saved results), rebuild the site (`python scripts/build_site.py`), register (`python mlops/register_model.py`),
   open a pull request with the "Model change" boxes ticked, and release.

## 7. Monthly monitoring

On the machine that holds the Kaggle data and the platform folder:
```bash
python orchestration/pipeline_flow.py --serve-monitoring    # stays running; notebooks 12 and 23 at 07:00 on the 1st
```
Windows alternative: Task Scheduler → Monthly → `python orchestration/pipeline_flow.py --problem 1 --from 12`.

## 8. Ownership

| Role | Owner |
|---|---|
| Service and model owner | @rnanda19 (CODEOWNERS) |
| Security incidents | private advisory: Security → Report a vulnerability |
