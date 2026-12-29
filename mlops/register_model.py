"""Register the platform's three REAL committed models in an MLflow model registry, from the saved results.

Reads only what the notebooks already produced - the fingerprint-verified model files and their saved metrics -
so it re-estimates nothing. One MLflow run per model records the headline holdout metrics, the governance verdict
(Problem 14's executive aggregation, executive_dashboard_data.json) as tags and the model + fingerprint as
artifacts, then creates a registry version whose alias follows that verdict: "champion" when the problem is
recommended for production, otherwise "conditional".

    pip install -r requirements-ops.txt
    python mlops/register_model.py --dry-run                       # show what would be registered
    python mlops/register_model.py                                 # local registry: mlops/mlflow.db
    mlflow ui --backend-store-uri sqlite:///mlops/mlflow.db         # browse at http://127.0.0.1:5000

Problems 1-2 (the champion PD model) are not registered from here: that model is deliberately not in this public
repository. Set MLFLOW_TRACKING_URI to use a shared tracking server instead.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")  # no usage data leaves the institution
os.environ.setdefault("DO_NOT_TRACK", "1")
DASHBOARD = ROOT / "14_Problem14_Executive_Decision_Support_Dashboard/src/executive_dashboard_data.json"

MODELS: dict[int, dict] = {
    5: {
        "name": "amex-riskiq-p05-early-payment-default",
        "model": "05_Problem5_Early_Payment_Default_Detection/models/early_default_xgboost_k3.joblib",
        "results": "05_Problem5_Early_Payment_Default_Detection/reports/modeling/early_window_modeling_results.json",
        "path": ["results_by_k", "3"],
        "metrics": ["holdout_auc", "holdout_amex_metric", "auc_retention_pct_of_full_history"],
    },
    6: {
        "name": "amex-riskiq-p06-dynamic-behavioral",
        "model": "06_Problem6_Dynamic_Behavioral_Credit_Scoring/models/dynamic_behavioral_xgboost_w3.joblib",
        "results": "06_Problem6_Dynamic_Behavioral_Credit_Scoring/reports/modeling/"
        "dynamic_behavioral_scoring_modeling_results.json",
        "path": ["results_by_w", "3"],
        "metrics": ["holdout_auc", "holdout_pr_auc", "holdout_amex_metric", "auc_retention_pct_of_full_history"],
    },
    9: {
        "name": "amex-riskiq-p09-collections-propensity",
        "model": "09_Problem9_Collections_Optimization/src/collections_propensity_xgboost.joblib",
        "results": "09_Problem9_Collections_Optimization/src/collections_deployment_policy.json",
        "path": [],
        "metrics": ["reproduced_holdout_roc_auc", "reproduced_holdout_pr_auc"],
    },
}


def _json(rel: str | Path) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def verdicts() -> dict[int, bool | None]:
    return {r["problem_number"]: r["recommended_for_production"] for r in _json(DASHBOARD)["rows"]}


def summarise() -> list[dict]:
    v = verdicts()
    out = []
    for problem, spec in MODELS.items():
        saved = _json(spec["results"])
        for p in spec["path"]:
            saved = saved[p]
        model = ROOT / spec["model"]
        sha = hashlib.sha256(model.read_bytes()).hexdigest()
        recorded = Path(str(model) + ".sha256").read_text().split()[0]
        if sha != recorded:
            raise SystemExit(f"{model.name}: fingerprint mismatch - refusing to register")
        recommended = bool(v.get(problem))
        out.append(
            {
                "problem": problem,
                "name": spec["name"],
                "model": model,
                "sha256": sha,
                "metrics": {m: float(saved[m]) for m in spec["metrics"]},
                "recommended_for_production": recommended,
                "alias": "champion" if recommended else "conditional",
            }
        )
    return out


def register(entries: list[dict]) -> None:
    import mlflow

    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", f"sqlite:///{ROOT / 'mlops' / 'mlflow.db'}"))
    mlflow.set_experiment("amex-riskiq")
    client = mlflow.MlflowClient()
    for e in entries:
        with mlflow.start_run(run_name=e["name"]) as run:
            mlflow.log_metrics(e["metrics"])
            mlflow.set_tags(
                {
                    "problem": str(e["problem"]),
                    "sha256": e["sha256"],
                    "recommended_for_production": str(e["recommended_for_production"]).lower(),
                    "verdict_source": "Problem 14 executive_dashboard_data.json",
                }
            )
            mlflow.log_artifact(str(e["model"]), artifact_path="model")
            mlflow.log_artifact(str(e["model"]) + ".sha256", artifact_path="model")
            uri = f"runs:/{run.info.run_id}/model/{e['model'].name}"
        version = mlflow.register_model(uri, e["name"])
        client.set_registered_model_alias(e["name"], e["alias"], version.version)
        print(f"{e['name']} v{version.version} -> alias {e['alias']}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    entries = summarise()
    for e in entries:
        print(json.dumps({k: (str(v) if isinstance(v, Path) else v) for k, v in e.items()}))
    if not args.dry_run:
        register(entries)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
