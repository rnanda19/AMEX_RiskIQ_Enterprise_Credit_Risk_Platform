# AMEX Enterprise Credit Risk Platform -- Expected Credit Loss (IFRS9/CECL) Scoring API.
# Wraps ecl_calculator.compute_ecl() (Notebook 32's real, frozen ECL policy) as a deployable
# FastAPI service, mirroring Problem 5's real_default_service.py pattern. This service does NOT
# compute PD or severity tier itself -- it expects both as inputs, exactly as Notebook 31's own
# real pipeline does (PD from Problem 1's deployed model, severity tier from Problem 4's).
# Hardened 2026-12-29: security and operations (named API keys, rate limit, SHA-256 artifact fingerprints,
# /ready, /metrics, JSON logs) come from riskiq_gateway.py, the platform-wide gateway vendored beside this file.
# Run with:
#     uvicorn ecl_scoring_service:app --host 0.0.0.0 --port 8003
import logging
import os
from pathlib import Path
from typing import List, Optional

import riskiq_gateway as gw
from ecl_calculator import compute_ecl, explain_ecl
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

GATE = gw.Gateway("p03_expected_credit_loss", version="1.0.0")

# Self-contained default: the bundle ships alongside this file (see Notebook 32's real output,
# copied here). Override with AMEX_ECL_BUNDLE_PATH to point elsewhere.
BUNDLE_PATH = Path(os.environ.get("AMEX_ECL_BUNDLE_PATH", str(Path(__file__).parent / "ecl_scoring_bundle.json")))
bundle: dict = {"tier_order": []}
try:
    bundle = GATE.verified(BUNDLE_PATH, "json")
    _ = bundle["tier_order"], bundle["macro_scenarios"]
    GATE.mark_loaded()
except Exception as _exc:  # noqa: BLE001 - start degraded (/ready 503) instead of crashing
    GATE.load_failed(_exc)


class ECLRequest(BaseModel):
    customer_id: Optional[str] = None
    pd_12m: float = Field(
        ..., ge=0.0, le=1.0, description="Customer's real 12-month PD from Problem 1's champion model"
    )
    severity_tier: str = Field(..., description="One of the real severity tiers from Problem 4's model")


class ReasonCode(BaseModel):
    factor: str
    detail: str


class ECLResponse(BaseModel):
    customer_id: Optional[str] = None
    ifrs9_stage: int
    ecl_ifrs9_usd: float
    ecl_cecl_usd: float
    pd_lifetime: float
    pd_12m_macro_adj: float
    pd_lifetime_macro_adj: float
    top_reasons: List[ReasonCode] = []


app = FastAPI(
    title="AMEX Enterprise Credit Risk Platform -- Expected Credit Loss (IFRS9/CECL) API",
    description="Computes IFRS9-staged and CECL Expected Credit Loss for one customer, given "
    "their real PD and severity tier. See /model-info for the real frozen policy "
    "this service applies (Notebook 30's ECL policy, Notebook 32's deployment bundle).",
    version="1.0.0",
)

GATE.install(app)


@app.get("/health")
def health():
    return GATE.health(tier_order=bundle["tier_order"])


@app.get("/model-info")
def model_info():
    GATE.require_ready()
    return {
        **GATE.security_info(),
        "tier_order": bundle["tier_order"],
        "lgd_by_tier": bundle["lgd_by_tier"],
        "ead_per_account_usd": bundle["ead_per_account_usd"],
        "sicr_pd_multiple": bundle["sicr_pd_multiple"],
        "stage3_pd_threshold": bundle["stage3_pd_threshold"],
        "lifetime_pd_multiplier": bundle["lifetime_pd_multiplier"],
        "macro_scenarios": bundle["macro_scenarios"],
        "portfolio_avg_pd_12m": bundle["portfolio_avg_pd_12m"],
        "generated_at_utc": bundle.get("generated_at_utc"),
    }


@app.post("/score", response_model=ECLResponse)
def score(request: Request, body: ECLRequest):
    GATE.require_ready()
    if body.severity_tier not in bundle["tier_order"]:
        raise HTTPException(
            status_code=422,
            detail=f"severity_tier must be one of {bundle['tier_order']}, got {body.severity_tier!r}",
        )
    try:
        result = compute_ecl(body.pd_12m, body.severity_tier, bundle)
        reasons = explain_ecl(body.pd_12m, body.severity_tier, bundle)
    except Exception as exc:  # noqa: BLE001
        gw.log(logging.ERROR, "ECL computation failed", GATE.service, error=type(exc).__name__)
        raise HTTPException(status_code=500, detail="ECL computation failed") from exc
    GATE.decision(f"stage_{result['ifrs9_stage']}")
    return ECLResponse(customer_id=body.customer_id, top_reasons=reasons, **result)
