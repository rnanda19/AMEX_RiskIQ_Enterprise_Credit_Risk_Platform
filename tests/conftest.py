"""Shared fixtures for the platform-level tests: load any of the 14 services, fresh, under a chosen environment.

Services that need something the public repository deliberately does not contain get clearly-labelled SYNTHETIC
stand-ins: Problems 1-2 a tiny genuinely-fit logistic regression in a temporary project root (the real multi-GB
champion is not committed), Problems 12-13 the two-row fixture parquet already used by their own test suites.
Every other service runs against its REAL committed model or frozen policy.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from platform_services import BY_KEY, SERVICES  # noqa: E402

TEST_KEY = "platform-test-key"
_ENV_PREFIXES = ("AMEX_", "API_KEY")
_COUNTER = [0]


def clean_env(monkeypatch) -> None:
    for k in list(os.environ):
        if k.startswith(_ENV_PREFIXES):
            monkeypatch.delenv(k, raising=False)


def synthetic_project_root(tmp: Path) -> Path:
    """SYNTHETIC Problem 1/2 project root: a genuinely fit 3-column logistic regression, fingerprinted."""
    import joblib
    import numpy as np
    from sklearn.linear_model import LogisticRegression

    root = tmp / "synthetic_project"
    models = root / "pillars" / "model_development" / "models"
    policy_dir = root / "pillars" / "risk_tier_policy"
    for d in (models, policy_dir, root / "artifacts"):
        d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)
    X = rng.random((50, 3))
    joblib.dump(LogisticRegression().fit(X, (X[:, 0] > 0.5).astype(int)), models / "logistic_regression.joblib")
    joblib.dump(
        {
            "label_encoders": {"region": {"classes": ["north", "south", "__missing__"]}},
            "feature_medians": {"balance": 500.0, "spend_last_month": 120.0},
            "scaler": {"mean": np.zeros(3), "std": np.ones(3)},
            "all_feature_cols": ["balance", "spend_last_month", "region"],
            "categorical_encode_cols": ["region"],
            "numeric_feature_cols": ["balance", "spend_last_month"],
        },
        models / "preprocessing_artifacts.joblib",
    )
    for f in models.glob("*.joblib"):
        Path(str(f) + ".sha256").write_text(hashlib.sha256(f.read_bytes()).hexdigest() + "\n")
    (root / "artifacts" / "project_config.json").write_text(
        json.dumps({"pillar_dirs": {"model_development": str(models.parent), "risk_tier_policy": str(policy_dir)}})
    )
    (root / "artifacts" / "notebook_05_summary.json").write_text(
        json.dumps({"champion_model": "logistic_regression", "champion_metrics": {}})
    )
    real = json.loads((ROOT / "02_Problem2_Risk_Tier_Classification/docs/risk_tier_policy.json").read_text())
    (policy_dir / "risk_tier_policy.json").write_text(json.dumps(real))
    return root


def fixture_profile(key: str, tmp: Path) -> Path:
    s = BY_KEY[key]
    out = tmp / s["fixture"]["filename"]
    subprocess.run(
        [
            sys.executable,
            str(ROOT / ".github/scripts/make_ci_fixture_parquet.py"),
            "--module",
            s["fixture"]["module"],
            "--out",
            str(out),
        ],
        check=True,
    )
    return out


def load_service(key: str, monkeypatch, tmp_path: Path, keys: str | None = None, **env: str):
    """Import a fresh copy of the service module with a clean AMEX_* environment plus ``env``."""
    s = BY_KEY[key]
    clean_env(monkeypatch)
    if keys is not None:
        monkeypatch.setenv("AMEX_API_KEYS", keys)
    else:
        monkeypatch.setenv("API_KEY", TEST_KEY)
    if s["mount"] == "model" and "AMEX_PROJECT_ROOT" not in env:
        monkeypatch.setenv("AMEX_PROJECT_ROOT", str(synthetic_project_root(tmp_path)))
    if s["mount"] == "profile":
        var = next(iter(s["env"]))
        if var not in env:
            monkeypatch.setenv(var, str(fixture_profile(key, tmp_path)))
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    module_dir = ROOT / s["module_dir"]
    monkeypatch.syspath_prepend(str(module_dir))
    _COUNTER[0] += 1
    name = f"svc_{key}_{_COUNTER[0]}"
    spec = importlib.util.spec_from_file_location(name, module_dir / f"{s['module']}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def service(monkeypatch, tmp_path):
    def _load(key: str, **kw):
        return load_service(key, monkeypatch, tmp_path, **kw)

    return _load


ALL_KEYS = [s["key"] for s in SERVICES]
