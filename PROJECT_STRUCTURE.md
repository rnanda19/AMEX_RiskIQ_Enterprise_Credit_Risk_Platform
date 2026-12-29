# Project structure

The platform follows the Corporate Credit Risk IQ per-unit layout. AMEX's problem folders predate it, so the layout
is reached partly by **mapping** rather than moving files: the notebooks, services, Dockerfiles, tests and the live
GitHub Pages links all use the existing paths, and moving them would break them.

## Per-problem folder (`NN_ProblemN_<name>/`)

| Corporate layout | AMEX location | Notes |
|---|---|---|
| `README.md` | `README.md` | problem overview and results |
| `config/` (unit policy, frozen criteria) | `config/PNN_policy.json` | documented thresholds copied from `docs/*policy*.json` and the saved validation table; not frozen with a hash before modelling |
| `artifacts/` (saved results) | `artifacts/` + `reports/modeling/`, `reports/validation_deployment/`, `docs/*.json`, `src/*_deployment_policy.json` | the notebooks write results next to their reports; `artifacts/PNN_report_feed.json` and `artifacts/PNN_criteria.csv` are new |
| `docs/` (model card) | `MODEL_CARD.md` (problem root) + `docs/` | the model card stays at the problem root, where the tests and links expect it |
| `models/` | `models/` | binaries or a `README.md` pointer (Problems 7, 8, 12, 13 apply frozen policies or reuse other problems' models) |
| `notebooks/` | `notebooks/` | unchanged; not re-executed |
| `reports/{word,excel,powerpoint,pdf,html,powerbi,charts}/` | same | the six-format executive pack from one feed; `reports/README.md` links every format live on Pages |
| (service) | `src/`, `tests/` | FastAPI service, Dockerfile, tests |

The notebooks' own reports stay in their topic folders (`reports/financial_impact_reporting_packaging/`,
`reports/executive_reports/`, ...); they are historical outputs and are still checked by
`scripts/check_report_consistency.py`.

## Platform level

| Path | What it holds |
|---|---|
| `00_Executive_Rollup_Report/` | roll-up: `artifacts/PNN_rollup.json` (one per problem) + `rollup_summary.json`, `reports/` (six formats), and the notebooks' earlier roll-up files at the folder root |
| `config/` | `pipeline_config.json`, `data_contract.json`, `dq_rules.json` |
| `governance/` | `model_inventory.json`, `model_findings.csv`, `evidence_ledger.csv`, `data_dictionary.csv`, `data_provenance_log.csv` (hashes pending a laptop run), `policy_change_log.csv`, `correction_register.csv`, `environment_packages.csv` |
| `src/reporting/` | `amex_feeds.py` (feeds from saved results), `exec_report.py` + `templates/` + `assets/` (vendored renderer, ECharts) |
| `src/runtime/` | `nb_runtime.py`, `temp_monitor.py`, `temp_sources.py` (owner's notebook runtime) |
| `shared/` | gateway and shared library vendored into every service |
| `scripts/` | generators and checks (`build_exec_reports.py`, `build_governance.py`, `build_site.py`, `check_report_consistency.py`, ...) |
| `deploy/`, `loadtest/`, `mlops/`, `orchestration/`, `agents/` | Kubernetes and observability, k6, MLflow, Prefect, MCP |
| `docs/` | ARCHITECTURE, RUNBOOK, ADRs, architecture diagram |

## Regenerate

```bash
python scripts/build_exec_reports.py     # feeds, criteria, roll-up records, six formats per problem + roll-up
python scripts/build_governance.py       # governance/ and config/
python scripts/build_site.py             # README blocks, website
python scripts/check_report_consistency.py
```

`make generated` runs the `--check` form of each, as CI does.
