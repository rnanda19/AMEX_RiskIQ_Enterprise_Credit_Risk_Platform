"""Model Context Protocol (MCP) server: lets AI agents (Claude, Copilot agents, internal LLM assistants) use the
AMEX RiskIQ platform through governed, read-only tools.

The agent never touches a model file: scoring tools call the deployed, authenticated FastAPI services (API key,
rate limit, input validation, Prometheus metrics), so every agent request is metered and logged like any other
client. Result tools serve the notebooks' saved, validated outputs. No tool can change a model, a policy or a
governance decision.

    pip install -r requirements-ops.txt
    python agents/mcp_server.py                       # stdio transport (Claude Desktop, Claude Code, IDE agents)
    python agents/mcp_server.py --http --port 8099    # streamable HTTP transport at http://127.0.0.1:8099/mcp

Environment: API_KEY (sent as X-API-Key), AMEX_<KEY>_URL per service (default http://127.0.0.1:<port>, e.g.
AMEX_P05_URL).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

ROOT = Path(os.environ.get("AMEX_REPO_ROOT", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT / "scripts"))
from platform_services import BY_KEY  # noqa: E402

TIMEOUT = float(os.environ.get("AMEX_MCP_TIMEOUT", "10"))
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
DASHBOARD = "14_Problem14_Executive_Decision_Support_Dashboard/src/executive_dashboard_data.json"

mcp = MCPServer(
    "amex-riskiq",
    title="AMEX RiskIQ",
    version="1.0.0",
    instructions=(
        "Credit-risk tools over a 14-problem platform built on the public Kaggle AMEX Default Prediction data. "
        "Quote figures exactly as the tools return them and say which problem they come from; dollar values are "
        "internal management estimates, not audited figures, and ASSUMPTION-labelled values are not measured. "
        "Present scores as decision support for a human credit officer, never as a final credit decision."
    ),
)


def _url(key: str) -> str:
    return os.environ.get(f"AMEX_{key.upper()}_URL", f"http://127.0.0.1:{BY_KEY[key]['port']}")


def _call(key: str, method: str, path: str, body: dict | None = None, params: dict | None = None) -> Any:
    headers = {"X-API-Key": os.environ.get("API_KEY", "")}
    try:
        r = httpx.request(method, _url(key) + path, json=body, params=params, headers=headers, timeout=TIMEOUT)
    except httpx.HTTPError as e:
        return {
            "error": f"service {key} unreachable at {_url(key)} ({type(e).__name__}) - start it with docker compose up"
        }
    if r.status_code != 200:
        return {"error": f"service {key} returned HTTP {r.status_code}", "detail": r.text[:500]}
    return r.json()


def _json(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- scoring (through the governed APIs)


@mcp.tool(annotations=READ_ONLY)
def score_early_payment_default(features: dict[str, float | str | None], explain: bool = True) -> dict:
    """Problem 5: default probability from a customer's FIRST 3 statements (missing features use training medians)."""
    return _call("p05", "POST", "/score", features, {"explain": str(explain).lower()})


@mcp.tool(annotations=READ_ONLY)
def score_dynamic_behavioral(features: dict[str, float | None], explain: bool = True) -> dict:
    """Problem 6: recency default probability from a customer's MOST RECENT 3 statements."""
    return _call("p06", "POST", "/score", features, {"explain": str(explain).lower()})


@mcp.tool(annotations=READ_ONLY)
def score_collections(current_statement: dict[str, float | None]) -> dict:
    """Problem 9: propensity-to-cure and treatment tier for one delinquent customer's current statement."""
    return _call("p09", "POST", "/score", {"current_statement": current_statement})


@mcp.tool(annotations=READ_ONLY)
def expected_credit_loss(pd_12m: float, severity_tier: str) -> dict:
    """Problem 3: IFRS9 stage and IFRS9/CECL expected credit loss for one customer, given PD and severity tier."""
    return _call("p03", "POST", "/score", {"pd_12m": pd_12m, "severity_tier": severity_tier})


@mcp.tool(annotations=READ_ONLY)
def service_health(service_key: str) -> dict:
    """Health of one service (p01..p14): artifacts verified and loaded, version, auth requirement."""
    if service_key not in BY_KEY:
        return {"error": f"unknown service {service_key!r}; use one of {sorted(BY_KEY)}"}
    return _call(service_key, "GET", "/health")


# ---------------------------------------------------------------- validated results (read-only)


@mcp.tool(annotations=READ_ONLY)
def platform_summary() -> dict:
    """Problem 14's executive aggregation: per-cycle platform net value, included/excluded problems, counts."""
    d = _json(DASHBOARD)
    return {k: v for k, v in d.items() if k != "rows"}


@mcp.tool(annotations=READ_ONLY)
def problem_result(problem_number: int) -> dict:
    """One problem's headline row (model-quality metric, per-cycle financial value, production recommendation)."""
    rows = {r["problem_number"]: r for r in _json(DASHBOARD)["rows"]}
    return rows.get(problem_number, {"error": "problem_number must be 1-13 (14 is the aggregation itself)"})


@mcp.prompt()
def credit_case_review(customer_id: str) -> str:
    """Prompt template: review one customer's credit-risk signals for a credit officer."""
    return (
        f"Review customer {customer_id}. Score them with score_dynamic_behavioral (explain=true), and if delinquent "
        "with score_collections. Explain each result from its top reasons, name the problem and model behind it, "
        "and recommend what the credit officer should check next - the officer decides, not you."
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="AMEX RiskIQ MCP server")
    ap.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8099)
    a = ap.parse_args()
    if a.http:
        mcp.run(transport="streamable-http", host=a.host, port=a.port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
