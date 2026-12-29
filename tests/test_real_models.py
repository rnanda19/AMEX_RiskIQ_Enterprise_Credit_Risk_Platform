"""Artifact integrity and scoring checks against the REAL committed models (Problems 5, 6 and 9) and frozen
policies. Real models are XGBoost classifiers trained by Notebooks 35, 39 and 51 on the Kaggle AMEX data."""

from __future__ import annotations

import hashlib
import json
import shutil

import numpy as np
import pytest
from conftest import BY_KEY, ROOT, TEST_KEY
from fastapi.testclient import TestClient

AUTH = {"X-API-Key": TEST_KEY}
REAL_MODEL_SERVICES = {
    "p05": ("05_Problem5_Early_Payment_Default_Detection/models", "AMEX_EPD_MODELS_DIR"),
    "p06": ("06_Problem6_Dynamic_Behavioral_Credit_Scoring/models", "AMEX_DBS_MODELS_DIR"),
}


def test_every_committed_artifact_matches_its_fingerprint():
    files = list(ROOT.glob("*/models/*.joblib")) + list(ROOT.glob("*/src/*.joblib")) + list(ROOT.glob("*/src/*.json"))
    checked = 0
    for f in files:
        side = f.with_name(f.name + ".sha256")
        if f.suffix == ".joblib":
            assert side.exists(), f"{f} has no fingerprint"
        if side.exists():
            assert hashlib.sha256(f.read_bytes()).hexdigest() == side.read_text().split()[0], f
            checked += 1
    assert checked >= 15


@pytest.mark.parametrize("key", sorted(REAL_MODEL_SERVICES))
def test_tampered_real_model_is_refused(service, key, tmp_path):
    rel, env = REAL_MODEL_SERVICES[key]
    bad = tmp_path / "models"
    shutil.copytree(ROOT / rel, bad)
    model_file = next(p for p in bad.glob("*.joblib") if "preprocessing" not in p.name)
    model_file.write_bytes(model_file.read_bytes() + b"tampered")
    mod = service(key, **{env: str(bad)})
    with TestClient(mod.app) as c:
        h = c.get("/health").json()
        assert h["status"] == "degraded" and h["load_error"] == "artifact fingerprint mismatch - file refused"
        assert "/" not in h["load_error"]
        assert c.get("/ready").status_code == 503
        assert c.post("/score", json={}, headers=AUTH).status_code == 503
        assert f'amex_artifact_integrity_failures_total{{service="{mod.GATE.service}"}}' in c.get("/metrics").text


def test_real_model_without_fingerprint_is_refused_unless_overridden(service, tmp_path):
    rel, env = REAL_MODEL_SERVICES["p05"]
    bare = tmp_path / "models"
    shutil.copytree(ROOT / rel, bare)
    for side in bare.glob("*.sha256"):
        side.unlink()
    mod = service("p05", **{env: str(bare)})
    with TestClient(mod.app) as c:
        assert c.get("/health").json()["load_error"] == "no fingerprint for the model file - refused"
    mod = service("p05", AMEX_ALLOW_UNVERIFIED_MODEL="1", **{env: str(bare)})
    with TestClient(mod.app) as c:
        assert c.get("/health").json()["status"] == "ok"


def test_tampered_p09_model_and_policy_are_refused(service, tmp_path):
    src = ROOT / "09_Problem9_Collections_Optimization/src"
    for name in ("collections_propensity_xgboost.joblib", "collections_deployment_policy.json"):
        shutil.copy(src / name, tmp_path / name)
        shutil.copy(src / (name + ".sha256"), tmp_path / (name + ".sha256"))
    policy = tmp_path / "collections_deployment_policy.json"
    policy.write_text(
        policy.read_text().replace('"recommended_for_production": true', '"recommended_for_production": false')
    )
    mod = service(
        "p09",
        AMEX_P9_POLICY_PATH=str(policy),
        AMEX_P9_MODEL_PATH=str(tmp_path / "collections_propensity_xgboost.joblib"),
    )
    with TestClient(mod.app) as c:
        assert c.get("/ready").status_code == 503
        assert c.get("/health").json()["load_error"] == "artifact fingerprint mismatch - file refused"


@pytest.mark.parametrize(
    "key,results,path",
    [
        (
            "p05",
            "05_Problem5_Early_Payment_Default_Detection/reports/modeling/early_window_modeling_results.json",
            ("results_by_k", "3"),
        ),
        (
            "p06",
            "06_Problem6_Dynamic_Behavioral_Credit_Scoring/reports/modeling/"
            "dynamic_behavioral_scoring_modeling_results.json",
            ("results_by_w", "3"),
        ),
    ],
)
def test_model_info_metrics_equal_the_saved_notebook_results(service, key, results, path):
    saved = json.loads((ROOT / results).read_text())
    for p in path:
        saved = saved[p]
    mod = service(key)
    with TestClient(mod.app) as c:
        info = c.get("/model-info", headers=AUTH).json()
    for metric, value in mod.REAL_HOLDOUT_METRICS.items():
        assert info[metric] == value == saved[metric], metric
    assert info["artifacts_verified"] is True and len(info["artifact_fingerprints_sha256_prefix"]) == 2


@pytest.mark.parametrize("key", ["p05", "p06"])
def test_vectorised_reason_codes_equal_one_by_one_occlusion(service, key):
    mod = service(key)
    cols = mod.all_feature_cols
    row = {cols[i]: float(mod.feature_medians.get(cols[i], 0.0)) + 3.0 * (i + 1) for i in range(0, 40, 4)}
    x = mod._vector(row)
    fast = mod._top_reason_codes(x, n=5)
    base = mod._baseline_vector()
    p0 = float(mod.model.predict_proba(x)[:, 1][0])
    slow = []
    for i, col in enumerate(cols):
        if x[0, i] == base[0, i]:
            continue
        occ = x.copy()
        occ[0, i] = base[0, i]
        slow.append((col, p0 - float(mod.model.predict_proba(occ)[:, 1][0])))
    slow.sort(key=lambda t: abs(t[1]), reverse=True)
    assert [r.factor for r in fast] == [c for c, _ in slow[:5]]
    assert np.allclose([r.contribution_to_predicted_pd for r in fast], [v for _, v in slow[:5]], atol=1e-6)


@pytest.mark.parametrize("key", ["p05", "p06"])
def test_batch_scoring_matches_single_and_enforces_the_limit(service, key):
    mod = service(key, AMEX_MAX_BATCH="3")
    cols = mod.all_feature_cols
    rows = [{cols[0]: float(v)} for v in (0.0, 1.0, 5.0)]
    with TestClient(mod.app) as c:
        single = [
            c.post("/score", json=r, headers=AUTH, params={"explain": "false"}).json()["predicted_pd"] for r in rows
        ]
        batch = c.post(
            "/score/batch",
            json={"customers": [{"customer_id": str(i), "features": r} for i, r in enumerate(rows)]},
            headers=AUTH,
        )
        assert batch.status_code == 200
        assert np.allclose([b["predicted_pd"] for b in batch.json()], single, atol=1e-7)
        too_big = {"customers": [{"features": {}}] * 4}
        assert c.post("/score/batch", json=too_big, headers=AUTH).status_code == 413
        assert c.post("/score/batch", json={"customers": []}, headers=AUTH).status_code == 422


def test_p09_real_model_scores_a_tier_with_reasons(service):
    mod = service("p09")
    stmt = {f: mod._MEANS[f] * 1.5 + 0.1 for f in mod.MONITORED_FEATURES[:5]}
    with TestClient(mod.app) as c:
        r = c.post("/score", json={"current_statement": stmt}, headers=AUTH).json()
    assert 0.0 <= r["propensity_to_cure"] <= 1.0
    assert r["treatment_tier"] in ("Automated Nudge", "Priority Outreach")
    assert r["recommended_for_production"] is True and len(r["top_reasons"]) <= 3


def test_registry_services_all_have_their_artifacts_in_the_build_context():
    for s in BY_KEY.values():
        for rel in s["code"] + s["artifacts"] + [s["requirements"]]:
            assert (ROOT / s["context"] / rel).is_file(), (s["key"], rel)
        for rel in s["artifacts"]:
            assert (ROOT / s["context"] / (rel + ".sha256")).is_file(), (s["key"], rel)
