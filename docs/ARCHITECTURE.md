# System Architecture - AMEX RiskIQ

![System architecture](architecture/system_architecture.svg)

AMEX RiskIQ follows the layered pattern a card issuer's credit-risk function uses: a **model and policy factory**
(73 notebooks, 14 business problems in 5 phases) that writes saved results, frozen policies and trained models; a
**serving layer** of 14 containerised FastAPI services behind one shared security/operations gateway; an
**observability layer** (Prometheus, Alertmanager, Grafana); an **MLOps layer** (MLflow registry, Prefect
orchestration); an **AI-agent layer** (Model Context Protocol, MCP); and an **executive reporting layer** (Problem 14
and the Executive Rollup). CI/CD (continuous integration / continuous delivery) and supply-chain security wrap every
layer. Views follow the C4 approach (Context → Containers → Deployment).

**Built** = implemented and tested in this repository. **Target** = what an institution adds in production (section 6).

## 1. Context (C4 level 1)

```mermaid
flowchart LR
    classDef ext fill:#0c1f44,stroke:#38bdf8,color:#e0f2fe
    classDef core fill:#172554,stroke:#3b82f6,color:#dbeafe
    classDef user fill:#1e293b,stroke:#93c5fd,color:#e2e8f0
    DATA[("Kaggle AMEX Default Prediction<br/>458,913 customers · monthly statements")]:::ext
    PLAT["AMEX RiskIQ<br/>14 problems · 73 notebooks · 14 secured APIs · reports"]:::core
    CRO(["Credit risk officers<br/>underwriting · line management"]):::user
    COL(["Collections teams"]):::user
    FIN(["Finance / provisioning<br/>IFRS9 · CECL"]):::user
    EXE(["Executives and<br/>risk committees"]):::user
    AGT(["AI assistants (MCP)"]):::user
    DATA --> PLAT
    PLAT -->|PD, tiers, early warning, reasons| CRO
    PLAT -->|propensity to cure, treatment tier| COL
    PLAT -->|stage, ECL| FIN
    PLAT -->|rollup dashboard · PDF · PPTX · XLSX · DOCX| EXE
    PLAT -->|read-only tools| AGT
```

## 2. Containers (C4 level 2)

```mermaid
flowchart TB
    classDef nb fill:#0c1f44,stroke:#38bdf8,color:#e0f2fe
    classDef svc fill:#172554,stroke:#3b82f6,color:#dbeafe
    classDef ops fill:#0f172a,stroke:#60a5fa,color:#e2e8f0
    subgraph NB["Notebooks 01-73 (saved results, policies, models, reports)"]
        P1["Phase 1: PD (1) · risk tiers (2)"]:::nb
        P2["Phase 2: ECL (3) · severity (4) · early default (5)"]:::nb
        P3["Phase 3: behavioral (6) · early warning (7) · roll rates (8)"]:::nb
        P4["Phase 4: collections (9) · credit line (10) · monitoring (11)"]:::nb
        P5["Phase 5: 360 view (12) · profitability (13) · executive (14)"]:::nb
        P1 --> P2 --> P3 --> P4 --> P5
    end
    GW["riskiq_gateway.py (in every service)<br/>fingerprints · API keys · rate limit · headers · metrics · JSON logs"]:::svc
    SVC["14 FastAPI services :8000-8014<br/>/score · /score/batch · /predict · /recommend · /profile ...<br/>/health · /ready · /metrics"]:::svc
    PROM["Prometheus · 8 alert rules"]:::ops
    AM["Alertmanager → on-call webhook"]:::ops
    GRAF["Grafana dashboard"]:::ops
    MLF["MLflow registry<br/>alias follows production verdict"]:::ops
    PRE["Prefect flow<br/>73 notebooks + monthly monitoring"]:::ops
    MCP["MCP server · read-only tools"]:::ops
    SITE["GitHub Pages site + README block<br/>scripts/build_site.py"]:::ops
    NB -->|frozen policies, models + .sha256| SVC
    GW --- SVC
    SVC -->|/metrics| PROM --> AM
    PROM --> GRAF
    NB --> MLF
    PRE --> NB
    MCP -->|X-API-Key| SVC
    NB --> SITE
```

## 3. Deployment (C4 level 3)

```mermaid
flowchart LR
    classDef k fill:#172554,stroke:#3b82f6,color:#dbeafe
    classDef c fill:#0c1f44,stroke:#38bdf8,color:#e0f2fe
    GH["GitHub Actions<br/>CI · Security · CodeQL · Scorecard"]:::c
    REL["Release (tag vX.Y.Z)<br/>14 images · SBOM · provenance · cosign sign + verify · Trivy"]:::c
    GHCR[("ghcr.io/rnanda19/amex-riskiq-*")]:::c
    subgraph K8S["Kubernetes"]
        STG["amex-riskiq-staging<br/>1 replica each"]:::k
        PRD["amex-riskiq<br/>3 replicas each · HPA 2-6 · PDB"]:::k
        KYV["Kyverno: signed images only"]:::k
    end
    GH --> REL --> GHCR
    GHCR -->|Deploy workflow: staging → smoke| STG
    STG -->|approval → production → smoke → rollback on failure| PRD
    KYV -.-> STG
    KYV -.-> PRD
```

Each pod: restricted Pod Security, non-root 10001, read-only root filesystem, capabilities dropped, readiness on
`/ready` (503 until every artifact is fingerprint-verified), default-deny NetworkPolicy (ingress only from the
ingress controller and monitoring; egress DNS only), TLS ingress with one host per service.

## 4. Request path (one scoring call)

1. Ingress (TLS, 100 requests/s) → Service → pod.
2. Gateway: request id (echo a safe `X-Request-ID` or create one) → body-size limit → API key (constant-time against
   every configured key) → per-client token bucket.
3. Handler: refuses with 503 unless the artifacts were verified; validates the input (Pydantic schema built from the
   real feature list); scores; computes exact per-customer reason codes (occlusion against the real model, batched in
   one prediction call).
4. Response with security headers; metrics updated; one JSON log line without feature values or client identity.

## 5. Why these choices
See the [ADRs](adr/): shared vendored gateway, fingerprint before load, saved results as the single source for the
site, registry alias from the production verdict, one worker per container, fail-closed keys.

## 6. Built vs target state

| Area | Built here | Target in an institution |
|---|---|---|
| Data | Kaggle AMEX extract, offline notebooks | governed feature store, daily statement feeds, data contracts |
| Problems 1-2 model | real champion trained and registered locally; not in this public repo (size) - services start degraded without it | model in a private registry / artifact store, mounted read-only and fingerprinted |
| Problems 12-13 profiles | real per-customer parquet produced locally; CI uses a two-row SYNTHETIC fixture | refreshed profile tables in a database behind the lookup API |
| Secrets | Kubernetes Secret / environment variables | external secret manager (Vault, cloud KMS), automatic rotation |
| Auth | named API keys; OAuth2/JWT pilot on Problem 7 | central identity provider (OIDC), per-scope tokens on every service |
| Monitoring | Prometheus metrics, 8 alerts, Grafana; monthly monitoring notebooks via Prefect | on-call rota, SLO reporting, automated drift retraining proposals |
| Deployment | staging → production workflow with smoke tests and rollback (runs when cluster secrets exist) | multi-region, blue/green, change-management records |
