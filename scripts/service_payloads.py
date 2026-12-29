"""Valid example requests for every service, built from the repository's own committed artifacts (policies and
bundles) - shared by the smoke test, the platform tests and the k6 load test (loadtest/payloads.json).

The request bodies are synthetic (no customer data exists in this public repository); they only exercise the real
code paths against the real frozen policies and models.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def ews_statements() -> list[dict]:
    """Problem 7: 4 baseline statements with real variance per monitored feature, then one deviating statement."""
    feats = _load("07_Problem7_Early_Warning_System/src/early_warning_deployment_policy.json")["monitored_features"]
    return [{f: float(i) for f in feats} for i in range(4)] + [{f: 100.0 for f in feats}]


def request_for(service: dict) -> tuple[str, str, object]:
    """(method, path, json body or None) for the service's main endpoint."""
    smoke = service["smoke"]
    body = smoke["body"]
    if body == "@ecl":
        tiers = _load("03_Problem3_Expected_Credit_Loss_IFRS9_CECL/src/ecl_scoring_bundle.json")["tier_order"]
        body = {"customer_id": "SMOKE-1", "pd_12m": 0.12, "severity_tier": tiers[-1]}
    elif body == "@ews":
        body = {"customer_id": "SMOKE-1", "statements": ews_statements()}
    return smoke["method"], smoke["path"], body


def write_k6_payloads(path: Path) -> str:
    from platform_services import SERVICES

    out = {}
    for s in SERVICES:
        method, p, body = request_for(s)
        out[s["key"]] = {"method": method, "path": p, "body": body, "auth": s["smoke"].get("auth", "api_key")}
    text = json.dumps(out, indent=1, sort_keys=True) + "\n"
    if path is not None:
        path.write_text(text, encoding="utf-8")
    return text
