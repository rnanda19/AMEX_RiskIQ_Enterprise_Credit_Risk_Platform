"""Report feeds for the AMEX RiskIQ platform: one feed per problem ("unit") and one for the executive roll-up.

Every feed is built ONLY from the problem's own saved results committed in this repository (the JSON/CSV files the
notebooks wrote) - no raw Kaggle data, no model re-run, no typed-in numbers. `src/reporting/exec_report.py` (vendored
from Corporate Credit Risk IQ) renders each feed into Word, Excel, PowerPoint, PDF, an interactive offline HTML report
and a Power BI pack, so every format shows the same truth. The feed's content hash (`same_truth_sha256`) is printed in
every format and checked by `tests/test_exec_reports.py`.

Criteria scorecard: AMEX did not freeze criteria with a hash before modelling, so each problem's set is labelled
"documented thresholds": the pass/fail KPI targets its policy notebook wrote to docs/*policy*.json and the pass/fail
rows of its saved statistical-validation table (rows whose target is "reported" are reporting requirements, not
gates, and are left out). Observed values and pass/fail come from the saved results only.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PAGES = "https://rnanda19.github.io/AMEX_RiskIQ_Enterprise_Credit_Risk_Platform"
P14 = "14_Problem14_Executive_Decision_Support_Dashboard"
ROLLUP_DIR = "00_Executive_Rollup_Report"
CRITERIA_LABEL = "documented thresholds"
DATA_FOOTER = (
    "Data: Kaggle American Express Default Prediction (public, anonymised monthly card statements) - "
    "figures read from this problem's saved notebook results; dollar values are internal management estimates."
)


# ------------------------------------------------------------------------------------------------ helpers
def rel(path: Path | str) -> str:
    p = Path(path)
    return (p if not p.is_absolute() else p.relative_to(ROOT)).as_posix()


@lru_cache(maxsize=None)
def j(path: str) -> Any:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def csv(path: str) -> pd.DataFrame:
    return pd.read_csv(ROOT / path)


def money(v: float) -> str:
    """$432.13M, $5.19B, $315.8K - the same shorthand as the README, the site and the notebooks' dashboards."""
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            return f"${v / div:.2f}{suf}" if div >= 1e6 else f"${v / div:.1f}{suf}"
    return f"${v:,.0f}"


def r4(v: float) -> str:
    return f"{v:.4f}"


def folder(n: int) -> str:
    return next(p.name for p in ROOT.glob(f"{n:02d}_Problem{n}_*") if p.is_dir())


def dash() -> dict:
    return j(f"{P14}/src/executive_dashboard_data.json")


def dash_row(n: int) -> dict:
    return next(r for r in dash()["rows"] if r["problem_number"] == n)


def _num(t: str) -> tuple[str, float | None]:
    """'>=1.5x' -> ('>=', 1.5); '>0.2575 (no-skill)' -> ('>', 0.2575); 'True' -> ('==', None)."""
    import re

    m = re.match(r"\s*(>=|<=|>|<)\s*(-?\d+(?:\.\d+)?)", str(t))
    return (m.group(1), float(m.group(2))) if m else ("==", None)


def crit(cid: str, criterion: str, threshold: str, observed: Any, passed: bool, source: str) -> dict:
    return {
        "id": cid,
        "criterion": criterion,
        "threshold": threshold,
        "observed": observed if isinstance(observed, str) else _fmt_obs(observed),
        "status": "Pass" if bool(passed) else "Fail",
        "source": source,
    }


def _fmt_obs(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return f"{v:.4f}" if abs(v) < 10 else f"{v:,.2f}"
    return str(v)


def validation_criteria(code: str, path: str) -> list[dict]:
    """Pass/fail rows of a saved statistical-validation table; 'reported' rows are not gates and are skipped."""
    df = csv(path)
    out = []
    for i, r in df.iterrows():
        target = str(r["target"])
        if "reported" in target.lower():
            continue
        out.append(
            crit(
                f"{code}-V{i + 1:02d}",
                str(r["test"]),
                target,
                str(r["value"]),
                str(r["pass"]).strip().lower() == "true",
                path,
            )
        )
    return out


def suggestions_table(path: str) -> pd.DataFrame:
    df = csv(path)
    if "org_level" in df.columns:
        return df.rename(columns={"org_level": "audience", "suggestion": "recommendation (notebook text, verbatim)"})
    return df


# ------------------------------------------------------------------------------------------------ units
UNIT_META = {
    1: ("Which customers will default? A static probability of default (PD) for every customer.", "XGBoost champion"),
    2: ("Which risk tier does each customer belong to?", "Business-rule tiers on the champion PD"),
    3: ("How much should be provisioned under IFRS 9 and CECL?", "3-stage IFRS 9 and lifetime CECL engine"),
    4: ("How severe will a default be (loss given default by tier)?", "Severity score with tiered LGD"),
    5: ("Can a default be flagged from the first statements only?", "XGBoost on the first K=3 statements"),
    6: ("Does a recency-weighted behavioral score keep its power?", "XGBoost on the last W=3 statements"),
    7: ("Which customers are drifting away from their own baseline?", "Rolling z-score early-warning alerts"),
    8: ("How do customers roll between severity states?", "Markov transition matrix"),
    9: ("Whom should collections call first?", "Propensity-to-cure XGBoost + treatment tiers"),
    10: ("Which credit lines should be raised, held, cut or frozen?", "Risk level x PD trend action matrix"),
    11: ("Is the portfolio as a whole deteriorating this month?", "Streaming control limits + breach alerts"),
    12: ("One view of each customer across every model?", "Unified risk score over Problems 1, 6, 9, 10"),
    13: ("Which customers are profitable after risk?", "PD-adjusted revenue minus expected loss"),
    14: ("What is the whole platform worth, and what is in production?", "Aggregation of Problems 1-13"),
}


def _base(n: int) -> dict:
    row = dash_row(n) if n != 14 else None
    q, method = UNIT_META[n]
    name = row["problem_name"] if row else "Executive Decision Support Dashboard"
    return {
        "n": n,
        "code": f"P{n:02d}",
        "folder": folder(n),
        "name": name,
        "question": q,
        "method": method,
        "phase": row["phase"] if row else "Phase 5 -- Customer & Business Intelligence",
        "category": row["category"] if row else "bi_aggregation",
        "value_usd": row["financial_value_usd"] if row else dash()["total_platform_net_value_usd"],
        "value_label": (row["financial_label"] if row else "Total platform net value per cycle") or "",
        "recommended": row["recommended_for_production"] if row else True,
        "kpis": [],
        "criteria": [],
        "tables": {},
        "charts": [],
        "bullets": [],
        "findings": [],
        "assumptions": [],
        "sources": set(),
    }


def _kpi(u: dict, label: str, value: str, note: str = "", tone: str | None = None) -> None:
    u["kpis"].append({"label": label, "value": value, "note": note, "tone": tone})


def _src(u: dict, *paths: str) -> None:
    u["sources"].update(paths)


def _value_kpi(u: dict) -> None:
    if u["value_usd"] is None:
        _kpi(u, "Value per cycle", "N/A (foundational)", "no standalone dollar figure exists for this problem")
        return
    label = "Net benefit per cycle" if u["n"] not in (3, 4, 5) else u["value_label"].split(" (")[0]
    if u["n"] == 3:
        label = "Reserve accuracy gain"
    _kpi(
        u,
        label,
        money(u["value_usd"]),
        f"exact ${u['value_usd']:,.2f}; Problem 14 aggregation (internal management estimate, unaudited)",
        "good",
    )


def unit1() -> dict:
    u = _base(1)
    a = j("02_Problem2_Risk_Tier_Classification/docs/risk_tier_rollup.json")["at_a_glance"]
    _src(
        u, "02_Problem2_Risk_Tier_Classification/docs/risk_tier_rollup.json", f"{P14}/src/executive_dashboard_data.json"
    )
    _kpi(u, "Champion holdout ROC-AUC", r4(a["champion_holdout_auc"]), f"{a['champion_model']} (Notebook 05 registry)")
    _kpi(
        u, "Holdout AMEX metric", r4(a["champion_holdout_amex_metric"]), "0.5 x normalised Gini + 0.5 x top-4% capture"
    )
    _kpi(u, "Champion model", str(a["champion_model"]), "selected in Notebook 05, registered in Notebook 09")
    _value_kpi(u)
    u["tables"]["registry"] = {
        "title": "Model registry (Notebook 09)",
        "df": pd.DataFrame(
            [
                {
                    "model": a["champion_model"],
                    "holdout ROC-AUC": round(a["champion_holdout_auc"], 4),
                    "holdout AMEX metric": round(a["champion_holdout_amex_metric"], 4),
                    "source": "01_.../models/README.md; 02_.../docs/risk_tier_rollup.json",
                }
            ]
        ),
    }
    u["bullets"] = [
        f"The {a['champion_model']} champion scores every customer with a holdout ROC-AUC of "
        f"{a['champion_holdout_auc']:.4f} and an AMEX competition metric of {a['champion_holdout_amex_metric']:.4f}.",
        "Problem 1 is foundational: its PD feeds Problems 2, 3, 6, 10, 12 and 13, so it carries no dollar figure of "
        "its own.",
        "The trained model (multi-GB) is not committed; the PD scoring service stays degraded (/ready 503) until the "
        "fingerprinted model is mounted.",
    ]
    u["findings"].append(
        "Source conflict: Problems 7, 11-13 and Problem 14's aggregation record a re-scored reference AUC of "
        f"{dash_row(1)['model_quality_value']:.4f}; Problem 1's own registry records "
        f"{a['champion_holdout_auc']:.4f}. Reports use the registry value; confirm the current run on the laptop."
    )
    u["no_criteria_note"] = "Problem 1's notebooks state KPI definitions but no numeric pass/fail threshold."
    u["verdict"] = "FOUNDATIONAL MODEL - champion registered; feeds Problems 2, 3, 6, 10, 12, 13"
    return u


def unit2() -> dict:
    u = _base(2)
    roll = j("02_Problem2_Risk_Tier_Classification/docs/risk_tier_rollup.json")
    a = roll["at_a_glance"]
    pol = j("02_Problem2_Risk_Tier_Classification/docs/risk_tier_policy.json")
    kt = pol["kpi_targets"]
    asg = csv("02_Problem2_Risk_Tier_Classification/data/risk_tier_assignments.csv")
    _src(
        u,
        "02_Problem2_Risk_Tier_Classification/docs/risk_tier_rollup.json",
        "02_Problem2_Risk_Tier_Classification/docs/risk_tier_policy.json",
        "02_Problem2_Risk_Tier_Classification/data/risk_tier_assignments.csv",
    )
    order = [t for t in pol["tier_order"] if t in set(asg["risk_tier_primary"])]
    g = asg.groupby("risk_tier_primary").agg(customers=("actual_default", "size"), defaults=("actual_default", "sum"))
    g = g.reindex(order)
    g["bad_rate"] = g["defaults"] / g["customers"]
    g["population_pct"] = 100 * g["customers"] / g["customers"].sum()
    tiers = g.reset_index().rename(columns={"risk_tier_primary": "tier"})
    tiers["bad_rate"] = tiers["bad_rate"].round(4)
    tiers["population_pct"] = tiers["population_pct"].round(2)
    ratio = float(g["bad_rate"].iloc[-1] / g["bad_rate"].iloc[0])
    mono = bool(g["bad_rate"].is_monotonic_increasing and g["bad_rate"].is_unique)
    _kpi(u, "Spearman(tier, default)", r4(dash_row(2)["model_quality_value"]), "holdout, Problem 14 aggregation")
    _kpi(u, "Cramer's V (tier vs default)", r4(a["cramers_v"]), "Notebook 21 chi-square effect size")
    _kpi(u, "Split-half PSI", f"{a['split_half_psi']:.4f}", f"target <= {kt['max_tier_population_psi_split_half']}")
    _kpi(u, "Customers tiered", f"{len(asg):,}", f"{len(order)} tiers ({pol['primary_method']} method)")
    _value_kpi(u)
    u["tables"]["tiers"] = {"title": "Default rate by risk tier (saved assignments)", "df": tiers}
    u["charts"].append(
        {
            "key": "tiers",
            "title": "Observed default rate by tier",
            "x": order,
            "series": [{"name": "bad rate", "data": [round(float(v), 4) for v in g["bad_rate"]]}],
            "y": "default rate",
        }
    )
    src = "02_.../docs/risk_tier_policy.json + data/risk_tier_assignments.csv"
    u["criteria"] = [
        crit(
            "P02-C1",
            "Bad-rate ratio top to bottom tier",
            f">= {kt['min_bad_rate_ratio_top_to_bottom_tier']}",
            f"{ratio:.1f}",
            ratio >= kt["min_bad_rate_ratio_top_to_bottom_tier"],
            src,
        ),
        crit(
            "P02-C2",
            "Split-half tier-population PSI",
            f"<= {kt['max_tier_population_psi_split_half']}",
            f"{a['split_half_psi']:.4f}",
            a["split_half_psi"] <= kt["max_tier_population_psi_split_half"],
            "02_.../docs/risk_tier_rollup.json",
        ),
        crit(
            "P02-C3",
            "Smallest tier population share (%)",
            f">= {kt['min_tier_population_pct']}",
            f"{g['population_pct'].min():.2f}",
            g["population_pct"].min() >= kt["min_tier_population_pct"],
            src,
        ),
        crit(
            "P02-C4",
            "Strictly monotonic bad rate across tiers",
            "true",
            mono,
            mono == kt["require_strict_monotonicity"],
            src,
        ),
    ]
    u["bullets"] = [
        f"{len(order)} tiers from the champion PD; bad rate rises from {g['bad_rate'].iloc[0]:.2%} ({order[0]}) to "
        f"{g['bad_rate'].iloc[-1]:.2%} ({order[-1]}).",
        f"Tiers are stable: split-half PSI {a['split_half_psi']:.4f}; Cramer's V {a['cramers_v']:.4f}.",
        "Fair-lending testing: " + str(a["fair_lending_testing_status"]) + ".",
    ]
    u["verdict"] = "FOUNDATIONAL - tiers validated (rank ordering and stability)"
    return u


def unit3() -> dict:
    u = _base(3)
    base = "03_Problem3_Expected_Credit_Loss_IFRS9_CECL"
    s31, s32, s33 = (j(f"{base}/artifacts/notebook_{k}_summary.json") for k in (31, 32, 33))
    kt = j(f"{base}/docs/ecl_policy.json")["kpi_targets"]
    st = csv(f"{base}/reports/ecl_modeling/ecl_stage_summary.csv")
    _src(u, f"{base}/artifacts/notebook_31_summary.json", f"{base}/artifacts/notebook_32_summary.json")
    _src(u, f"{base}/artifacts/notebook_33_summary.json", f"{base}/docs/ecl_policy.json")
    _src(
        u,
        f"{base}/reports/ecl_modeling/ecl_stage_summary.csv",
        f"{base}/reports/validation_deployment/p3_macro_sensitivity.csv",
    )
    _value_kpi(u)
    _kpi(u, "IFRS 9 ECL", money(s31["total_ecl_ifrs9_usd"]), f"holdout portfolio of {s31['n_holdout_customers']:,}")
    _kpi(u, "CECL ECL", money(s31["total_ecl_cecl_usd"]), "lifetime loss for every account")
    _kpi(u, "Flat-LGD baseline", money(s31["total_ecl_notebook_08_flat_usd"]), "Notebook 08, flat 45% LGD")
    _kpi(u, "Stage PSI (holdout)", f"{s32['psi']:.2e}", s32["psi_verdict"])
    u["tables"]["stages"] = {
        "title": "IFRS 9 stage summary",
        "df": st.rename(
            columns={
                "ifrs9_stage": "stage",
                "n_customers": "customers",
                "observed_default_rate": "observed default rate",
                "avg_pd_12m": "average 12m PD",
                "total_ecl_ifrs9_usd": "stage ECL (USD)",
                "pct_of_portfolio": "share of portfolio",
            }
        ),
    }
    u["tables"]["comparison"] = {
        "title": "ECL by methodology",
        "df": csv(f"{base}/reports/ecl_modeling/ecl_standard_comparison.csv").rename(
            columns={"total_ecl_usd": "total (USD)", "delta_vs_notebook_08_usd": "change vs Notebook 08 (USD)"}
        ),
    }
    u["tables"]["macro"] = {
        "title": "Macro scenario sensitivity",
        "df": csv(f"{base}/reports/validation_deployment/p3_macro_sensitivity.csv").rename(
            columns={"total_ecl_ifrs9_usd": "scenario provision (USD)"}
        ),
    }
    u["charts"].append(
        {
            "key": "stages",
            "title": "Provision by IFRS 9 stage (USD)",
            "x": [f"Stage {s}" for s in st["ifrs9_stage"]],
            "series": [{"name": "provision", "data": [round(float(v), 2) for v in st["total_ecl_ifrs9_usd"]]}],
            "y": "USD",
        }
    )
    s3 = float(st.loc[st["ifrs9_stage"] == 3, "pct_of_portfolio"].iloc[0]) * 100
    rates = st.sort_values("ifrs9_stage")["observed_default_rate"]
    mono = bool(rates.is_monotonic_increasing)
    src = f"{base}/docs/ecl_policy.json + reports/ecl_modeling/ecl_stage_summary.csv"
    u["criteria"] = [
        crit("P03-C1", "Default rate strictly rises Stage 1 -> 2 -> 3", "true", mono, mono, src),
        crit(
            "P03-C2",
            "Stage 3 share of portfolio (%)",
            f"{kt['min_stage3_population_pct']} to {kt['max_stage3_population_pct']}",
            f"{s3:.2f}",
            kt["min_stage3_population_pct"] <= s3 <= kt["max_stage3_population_pct"],
            src,
        ),
    ]
    u["bullets"] = [
        f"IFRS 9 staged provision {money(s31['total_ecl_ifrs9_usd'])} vs CECL {money(s31['total_ecl_cecl_usd'])} on "
        f"{s31['n_holdout_customers']:,} holdout customers; flat-LGD baseline "
        f"{money(s31['total_ecl_notebook_08_flat_usd'])}.",
        f"Reserve accuracy gain {money(s33['reserve_change_ifrs9_vs_flat_usd'])} - a provisioning-accuracy figure, "
        "kept "
        "beside (never added to) the platform's value total.",
        f"Standalone calculator self-test: {s32['self_test_customers_checked']:,} customers, "
        f"{s32['self_test_hard_mismatches']} mismatches; stage PSI {s32['psi']:.2e} ({s32['psi_verdict']}).",
    ]
    u["assumptions"].append(
        "Analyst hours, hourly cost and implementation cost in p3_financial_assumptions.json are ASSUMPTIONS."
    )
    u["verdict"] = "RECOMMENDED - IFRS 9 / CECL engine validated"
    return u


def unit4() -> dict:
    u = _base(4)
    base = "04_Problem4_Delinquency_Escalation_Loss_Severity"
    tv = j(f"{base}/reports/lgd_modeling/tier_validation_summary.json")
    s29 = j(f"{base}/artifacts/notebook_29_summary.json")
    kt = j(f"{base}/docs/lgd_policy.json")["kpi_targets"]
    _src(u, f"{base}/reports/lgd_modeling/tier_validation_summary.json", f"{base}/artifacts/notebook_29_summary.json")
    _src(u, f"{base}/docs/lgd_policy.json")
    _value_kpi(u)
    _kpi(
        u,
        "Severe-to-Low default ratio",
        f"{tv['severe_to_low_ratio']:.2f}x",
        "observed default rate, Severe vs Low tier",
    )
    _kpi(
        u,
        "Tier-LGD loss estimate",
        money(s29["loss_tier_lgd_usd"]),
        f"flat-LGD estimate {money(s29['loss_flat_lgd_usd'])}",
    )
    tiers = pd.DataFrame(tv["tier_stats"])
    u["tables"]["tiers"] = {"title": "Severity tiers (holdout)", "df": tiers}
    u["charts"].append(
        {
            "key": "tiers",
            "title": "Observed default rate by severity tier",
            "x": list(tiers["tier"]),
            "series": [{"name": "default rate", "data": [float(v) for v in tiers["observed_default_rate"]]}],
            "y": "default rate",
        }
    )
    src = f"{base}/docs/lgd_policy.json + reports/lgd_modeling/tier_validation_summary.json"
    u["criteria"] = [
        crit(
            "P04-C1",
            "Default-rate ratio top to bottom tier",
            f">= {kt['min_default_rate_ratio_top_to_bottom_tier']}",
            f"{tv['severe_to_low_ratio']:.2f}",
            tv["severe_to_low_ratio"] >= kt["min_default_rate_ratio_top_to_bottom_tier"],
            src,
        ),
        crit(
            "P04-C2",
            "Smallest tier population share (%)",
            f">= {kt['min_tier_population_pct']}",
            f"{tiers['population_pct_of_holdout'].min():.2f}",
            tiers["population_pct_of_holdout"].min() >= kt["min_tier_population_pct"],
            src,
        ),
        crit("P04-C3", "Strictly monotonic default rate", "true", tv["monotonic"], tv["monotonic"], src),
    ]
    u["bullets"] = [
        f"Three severity tiers; Severe accounts default {tv['severe_to_low_ratio']:.2f} times as often as Low.",
        f"Tiered LGD raises the loss estimate from {money(s29['loss_flat_lgd_usd'])} to "
        f"{money(s29['loss_tier_lgd_usd'])}.",
        f"Loss prevented per cycle {money(s29['loss_prevented_per_cycle_usd'])} (early intervention success rate is "
        "an ASSUMPTION).",
    ]
    u["assumptions"].append(
        "Intervention success rate and costs in artifacts/financial_assumptions.json are ASSUMPTIONS."
    )
    u["verdict"] = "RECOMMENDED - severity tiers validated"
    return u


def unit5() -> dict:
    u = _base(5)
    base = "05_Problem5_Early_Payment_Default_Detection"
    res = j(f"{base}/reports/modeling/early_window_modeling_results.json")
    k3 = res["results_by_k"]["3"]
    _src(u, f"{base}/reports/modeling/early_window_modeling_results.json", f"{base}/docs/early_default_policy.json")
    _value_kpi(u)
    _kpi(u, "Holdout AUC (K=3)", r4(k3["holdout_auc"]), f"{k3['holdout_customers']:,} holdout customers")
    _kpi(u, "AUC retention", f"{k3['auc_retention_pct_of_full_history']:.1f}%", "of the full-history champion AUC")
    _kpi(u, "Top-4% capture (K=3)", f"{k3['holdout_top4pct_capture']:.4f}", "share of defaulters in the riskiest 4%")
    ks = sorted(res["results_by_k"], key=int)
    df = pd.DataFrame([res["results_by_k"][k] for k in ks])[
        [
            "k",
            "holdout_auc",
            "holdout_amex_metric",
            "holdout_top4pct_capture",
            "auc_retention_pct_of_full_history",
            "meets_kpi_target",
        ]
    ]
    u["tables"]["by_k"] = {"title": "Early-window results by K statements", "df": df}
    u["charts"].append(
        {
            "key": "by_k",
            "title": "Holdout ROC-AUC by number of statements K",
            "x": [f"K={k}" for k in ks],
            "series": [{"name": "holdout AUC", "data": [round(float(v), 4) for v in df["holdout_auc"]]}],
            "y": "ROC-AUC",
        }
    )
    vpath = f"{base}/reports/validation_deployment/early_default_statistical_validation.csv"
    _src(u, vpath)
    u["criteria"] = validation_criteria("P05", vpath)
    u["tables"]["validation"] = {"title": "Statistical validation (Notebook 36)", "df": csv(vpath)}
    u["bullets"] = [
        f"From only the first 3 statements the model reaches holdout AUC {k3['holdout_auc']:.4f} - "
        f"{k3['auc_retention_pct_of_full_history']:.1f}% of the full-history champion.",
        "All four K values meet the 80% retention target: "
        f"{', '.join('K=' + str(k) for k in res['ks_meeting_kpi_target'])}.",
    ]
    u["verdict"] = "RECOMMENDED - early-window model meets every documented threshold"
    return u


def unit6() -> dict:
    u = _base(6)
    base = "06_Problem6_Dynamic_Behavioral_Credit_Scoring"
    res = j(f"{base}/reports/modeling/dynamic_behavioral_scoring_modeling_results.json")
    w3 = res["results_by_w"]["3"]
    _src(u, f"{base}/reports/modeling/dynamic_behavioral_scoring_modeling_results.json")
    _value_kpi(u)
    _kpi(u, "Holdout AUC-ROC (W=3)", r4(w3["holdout_auc"]), f"{w3['holdout_customers']:,} holdout customers")
    _kpi(u, "Defaulter capture rate", r4(dash_row(6)["model_quality_value"]), "recall at the F1-optimal threshold")
    _kpi(u, "AUC retention", f"{w3['auc_retention_pct_of_full_history']:.1f}%", "of the full-history champion AUC")
    ws = sorted(res["results_by_w"], key=int)
    df = pd.DataFrame(
        [
            {
                "W": int(w),
                "holdout AUC-ROC": round(res["results_by_w"][w]["holdout_auc"], 4),
                "PR-AUC": round(res["results_by_w"][w]["holdout_pr_auc"], 4),
                "early (first-K) AUC": round(res["recent_vs_early_comparison"][w]["early_auc"], 4),
                "meets target": res["results_by_w"][w]["meets_kpi_target"],
            }
            for w in ws
        ]
    )
    u["tables"]["by_w"] = {"title": "Recent (last W) vs early (first K) statements", "df": df}
    u["charts"].append(
        {
            "key": "by_w",
            "title": "Recent vs early windows: ROC-AUC",
            "x": [f"W=K={w}" for w in ws],
            "series": [
                {"name": "last W statements", "data": list(df["holdout AUC-ROC"])},
                {"name": "first K statements", "data": list(df["early (first-K) AUC"])},
            ],
            "y": "ROC-AUC",
        }
    )
    vpath = f"{base}/reports/validation_deployment/dynamic_behavioral_statistical_validation.csv"
    _src(u, vpath)
    u["criteria"] = validation_criteria("P06", vpath)
    u["tables"]["validation"] = {"title": "Statistical validation (Notebook 40)", "df": csv(vpath)}
    u["bullets"] = [
        f"The last 3 statements alone give holdout AUC-ROC {w3['holdout_auc']:.4f} "
        f"({w3['auc_retention_pct_of_full_history']:.1f}% of full history).",
        "This is an existing-book monitoring signal refreshed each month, not a new-account screen.",
    ]
    u["verdict"] = "RECOMMENDED - behavioral score meets every documented threshold"
    return u


def unit7() -> dict:
    u = _base(7)
    base = "07_Problem7_Early_Warning_System"
    pol = j(f"{base}/src/early_warning_deployment_policy.json")
    m = pol["winning_candidate_metrics"]
    res = j(f"{base}/reports/modeling/early_warning_modeling_results.json")
    _src(
        u,
        f"{base}/src/early_warning_deployment_policy.json",
        f"{base}/reports/modeling/early_warning_modeling_results.json",
    )
    _value_kpi(u)
    _kpi(u, "Default-rate lift", f"{m['default_rate_lift']:.2f}x", f"alerted vs base; {m['pct_alerted']:.2f}% alerted")
    _kpi(u, "Alert capture rate", r4(dash_row(7)["model_quality_value"]), "share of defaulters alerted (recall)")
    _kpi(u, "Customers alerted", f"{m['n_alerted']:,}", f"min deviation count {pol['winning_min_deviation_count']}")
    cands = pd.DataFrame(res["candidate_results"].values())[
        ["candidate_min_deviation_count", "n_alerted", "pct_alerted", "default_rate_lift", "recall", "meets_kpi_target"]
    ]
    u["tables"]["candidates"] = {"title": "Alert threshold candidates (Notebook 43)", "df": cands}
    u["charts"].append(
        {
            "key": "candidates",
            "title": "Default-rate lift by minimum deviation count",
            "x": [str(c) for c in cands["candidate_min_deviation_count"]],
            "series": [{"name": "lift", "data": [round(float(v), 3) for v in cands["default_rate_lift"]]}],
            "y": "lift (x)",
        }
    )
    vpath = f"{base}/reports/validation_deployment/early_warning_statistical_validation.csv"
    _src(u, vpath)
    u["criteria"] = validation_criteria("P07", vpath)
    u["tables"]["validation"] = {"title": "Statistical validation (Notebook 44)", "df": csv(vpath)}
    u["bullets"] = [
        f"Alerting at {pol['winning_min_deviation_count']} or more deviations flags {m['pct_alerted']:.2f}% of "
        "customers; "
        f"their default rate is {m['default_rate_lift']:.2f} times the base rate.",
        "The superseded first run (lift below its own target) is kept as a dated historical record in the problem "
        "README.",
    ]
    u["verdict"] = "RECOMMENDED - validated operating point meets the 1.5x lift target"
    return u


def unit8() -> dict:
    u = _base(8)
    base = "08_Problem8_Roll_Rate_Modeling"
    res = j(f"{base}/reports/modeling/roll_rate_modeling_results.json")
    _src(u, f"{base}/reports/modeling/roll_rate_modeling_results.json")
    _value_kpi(u)
    _kpi(u, "Severe-to-Low default ratio", f"{res['severe_to_low_default_rate_ratio']:.2f}x", "observed, holdout")
    _kpi(u, "P(Severe -> Severe)", f"{res['p_severe_severe']:.4f}", "persistence of the worst state")
    _kpi(u, "Transition pairs", f"{res['n_transition_pairs']:,}", "real month-to-month transitions observed")
    names = list(res["transition_matrix"])
    tm = pd.DataFrame(res["transition_matrix"]).T.reindex(index=names, columns=names).round(4)
    tm.insert(0, "from state", names)
    u["tables"]["matrix"] = {
        "title": "Transition probability matrix (from row to column)",
        "df": tm.reset_index(drop=True),
    }
    sd = pd.DataFrame(res["state_default_stats"]).T.reset_index().rename(columns={"index": "state"})
    u["tables"]["states"] = {"title": "Default rate by severity state", "df": sd}
    u["charts"].append(
        {
            "key": "states",
            "title": "Observed default rate by state",
            "x": list(sd["state"]),
            "series": [{"name": "default rate", "data": [round(float(v), 4) for v in sd["default_rate"]]}],
            "y": "default rate",
        }
    )
    vpath = f"{base}/reports/validation_deployment/roll_rate_statistical_validation.csv"
    _src(u, vpath)
    u["criteria"] = validation_criteria("P08", vpath)
    u["tables"]["validation"] = {"title": "Statistical validation (Notebook 48)", "df": csv(vpath)}
    u["bullets"] = [
        f"Severe-state customers default {res['severe_to_low_default_rate_ratio']:.2f} times as often as Low-state "
        "ones.",
        f"States persist: P(Severe -> Severe) = {res['p_severe_severe']:.4f}; a direct Low -> Severe jump is rare "
        f"({res['p_low_severe']:.6f}).",
    ]
    u["verdict"] = "RECOMMENDED - monotonicity and coherence gates met"
    return u


def unit9() -> dict:
    u = _base(9)
    base = "09_Problem9_Collections_Optimization"
    pol = j(f"{base}/src/collections_deployment_policy.json")
    res = j(f"{base}/reports/modeling/collections_modeling_results.json")
    _src(
        u,
        f"{base}/src/collections_deployment_policy.json",
        f"{base}/reports/modeling/collections_modeling_results.json",
    )
    _value_kpi(u)
    _kpi(u, "Propensity ROC-AUC", r4(pol["reproduced_holdout_roc_auc"]), "reproduced holdout; target >= 0.6")
    _kpi(
        u,
        "Holdout cure rate",
        f"{res['holdout_cure_rate']:.4f}",
        f"{res['n_holdout_eligible_statements']:,} eligible statements",
    )
    tiers = pd.DataFrame([{"tier": k, "statements": v} for k, v in res["treatment_tier_counts"].items()])
    rules = {t["name"]: t["rule"] for t in pol["treatment_tier_policy"]["tiers"]}
    tiers["rule (ASSUMPTION policy layer)"] = tiers["tier"].map(rules)
    u["tables"]["tiers"] = {"title": "Treatment tiers (holdout statements)", "df": tiers}
    u["charts"].append(
        {
            "key": "tiers",
            "title": "Holdout statements by treatment tier",
            "x": list(tiers["tier"]),
            "series": [{"name": "statements", "data": [int(v) for v in tiers["statements"]]}],
            "y": "statements",
        }
    )
    lo, hi = pol["roc_auc_ci_95"]
    u["criteria"] = [
        crit(
            "P09-C1",
            "Propensity-to-cure holdout ROC-AUC (reproduced)",
            f">= {pol['min_propensity_model_roc_auc_target']}",
            f"{pol['reproduced_holdout_roc_auc']:.4f}",
            pol["reproduced_holdout_roc_auc"] >= pol["min_propensity_model_roc_auc_target"],
            f"{base}/src/collections_deployment_policy.json",
        )
    ]
    u["bullets"] = [
        f"The propensity-to-cure model reaches ROC-AUC {pol['reproduced_holdout_roc_auc']:.4f} "
        f"(bootstrap 95% CI {lo:.4f}-{hi:.4f}) against a documented 0.6 target.",
        "Treatment tiers are a business-rule layer (ASSUMPTION): no contact-outcome data exists to fit a treatment "
        "model.",
    ]
    u["assumptions"].append("Treatment success rate and contact costs in financial_assumptions.json are ASSUMPTIONS.")
    u["verdict"] = "RECOMMENDED - propensity model meets its documented threshold"
    return u


def unit10() -> dict:
    u = _base(10)
    base = "10_Problem10_Credit_Line_Management"
    pol = j(f"{base}/src/credit_line_deployment_policy.json")
    res = j(f"{base}/reports/modeling/credit_line_modeling_results.json")
    _src(
        u,
        f"{base}/src/credit_line_deployment_policy.json",
        f"{base}/reports/modeling/credit_line_modeling_results.json",
    )
    _value_kpi(u)
    u["kpis"][-1]["tone"] = "warning"  # counted by Problem 14, but see the source-conflict finding
    _kpi(u, "Risk-level default ratio", f"{pol['risk_level_ratio']:.2f}x", "High vs Low risk level")
    _kpi(u, "Dynamic PD ROC-AUC", r4(pol["reproduced_dynamic_pd_roc_auc"]), "reused from Problem 6, reproduced")
    acts = pd.DataFrame([{"action": k, "customers": v} for k, v in res["action_tier_counts"].items()])
    u["tables"]["actions"] = {"title": "Credit-line actions (eligible population)", "df": acts}
    gaps = pd.DataFrame(
        [
            {"risk level": k, "gap CI low": v[0], "gap CI high": v[1]}
            for k, v in pol["trend_coherence_gap_ci_95"].items()
        ]
    )
    u["tables"]["coherence"] = {"title": "Trend-coherence gap 95% CI by risk level (Notebook 56)", "df": gaps}
    u["charts"].append(
        {
            "key": "actions",
            "title": "Customers by recommended action",
            "x": list(acts["action"]),
            "series": [{"name": "customers", "data": [int(v) for v in acts["customers"]]}],
            "y": "customers",
        }
    )
    mt = res["kpi_results"]["min_tier_population_pct"]
    src = f"{base}/src/credit_line_deployment_policy.json"
    u["criteria"] = [
        crit(
            "P10-C1",
            "Risk-level default rate strictly monotonic (with CI)",
            "true",
            pol["risk_level_monotonicity_ci_passed"],
            pol["risk_level_monotonicity_ci_passed"],
            src,
        ),
        crit(
            "P10-C2",
            "Trend coherence within every risk level (with CI)",
            "true",
            pol["trend_coherence_ci_passed"],
            pol["trend_coherence_ci_passed"],
            src,
        ),
        crit(
            "P10-C3",
            "Every risk x trend cell >= 10% of its expected share",
            "true",
            mt["passed"],
            mt["passed"],
            f"{base}/reports/modeling/credit_line_modeling_results.json",
        ),
    ]
    u["findings"].append(
        "Source conflict: the committed Notebook 56 deployment policy records meets_kpi_with_ci = false and "
        "recommended_for_production = false (trend coherence fails with CI), while Problem 14's aggregation (read from "
        "Notebook 57's summary, not committed) counts Problem 10 as recommended and includes its value. The problem "
        "README carries both statements. Laptop action: re-run Notebooks 54-57 and then 70-73."
    )
    u["bullets"] = [
        f"Risk levels separate defaults strongly ({pol['risk_level_ratio']:.2f}x High vs Low).",
        "Utilisation trend is reinterpreted as the PD trend (the data has no credit-limit field).",
        "The trend-coherence gate fails in the committed validation run - see the findings.",
    ]
    u["assumptions"].append("Limit-action costs and benefit rates in financial_assumptions.json are ASSUMPTIONS.")
    u["verdict"] = "SOURCE CONFLICT - committed validation not met; Problem 14 aggregation counts it as recommended"
    u["verdict_tone"] = "warning"
    return u


def unit11() -> dict:
    u = _base(11)
    base = "11_Problem11_Real_Time_Portfolio_Monitoring"
    pol = j(f"{base}/src/portfolio_monitoring_deployment_policy.json")
    m = pol["winning_candidate_metrics"]
    res = j(f"{base}/reports/modeling/portfolio_monitoring_modeling_results.json")
    _src(
        u,
        f"{base}/src/portfolio_monitoring_deployment_policy.json",
        f"{base}/reports/modeling/portfolio_monitoring_modeling_results.json",
    )
    _value_kpi(u)
    _kpi(
        u,
        "Cohort default-rate lift",
        f"{m['default_rate_lift']:.2f}x",
        f"{m['pct_alerted']:.2f}% of customers in alert cohorts",
    )
    _kpi(u, "Cohort capture rate", r4(dash_row(11)["model_quality_value"]), "share of defaulters in alert cohorts")
    _kpi(u, "MCC", f"{m['mcc']:.4f}", "Matthews correlation at the chosen candidate")
    cands = pd.DataFrame(res["candidate_results"].values())[
        [
            "candidate_consecutive_breach_months",
            "n_alerted",
            "pct_alerted",
            "default_rate_lift",
            "recall",
            "meets_kpi_target",
        ]
    ]
    u["tables"]["candidates"] = {"title": "Consecutive-breach candidates (Notebook 59)", "df": cands}
    u["charts"].append(
        {
            "key": "candidates",
            "title": "Cohort lift by consecutive breach months",
            "x": [str(c) for c in cands["candidate_consecutive_breach_months"]],
            "series": [{"name": "lift", "data": [round(float(v), 3) for v in cands["default_rate_lift"]]}],
            "y": "lift (x)",
        }
    )
    vpath = f"{base}/reports/validation_deployment/portfolio_monitoring_statistical_validation.csv"
    _src(u, vpath)
    u["criteria"] = validation_criteria("P11", vpath)
    u["tables"]["validation"] = {"title": "Statistical validation (Notebook 60)", "df": csv(vpath)}
    u["bullets"] = [
        f"Monthly control limits at {res['control_limit_k_sigma']} sigma over {res['n_calendar_months_covered']} "
        "months; "
        f"customers in an alert-month cohort default {m['default_rate_lift']:.2f} times the base rate.",
        "A month-level signal by construction - the confidence interval matters more than for per-customer models.",
    ]
    u["verdict"] = "RECOMMENDED - cohort lift meets the 1.3x target"
    return u


def unit12() -> dict:
    u = _base(12)
    base = "12_Problem12_360_Customer_Intelligence"
    pol = j(f"{base}/src/customer_intelligence_deployment_policy.json")
    res = j(f"{base}/reports/modeling/customer_intelligence_modeling_results.json")
    ci = res["kpi_results"]["composite_non_inferiority"]
    _src(
        u,
        f"{base}/src/customer_intelligence_deployment_policy.json",
        f"{base}/reports/modeling/customer_intelligence_modeling_results.json",
    )
    _value_kpi(u)
    _kpi(u, "Composite ROC-AUC", r4(pol["reproduced_unified_roc_auc"]), "unified score, reproduced holdout")
    _kpi(u, "Best single-signal AUC", r4(ci["best_single_signal_auc"]), "static PD (Problem 1 re-score)")
    _kpi(
        u,
        "Customers profiled",
        f"{res['eligible_population']:,}",
        f"{res['collections_eligible_population']:,} in collections",
    )
    sig = pd.DataFrame(
        [
            {"signal": "unified composite", "ROC-AUC": round(ci["unified_roc_auc"], 4)},
            {"signal": "static PD", "ROC-AUC": round(ci["static_pd_roc_auc"], 4)},
            {"signal": "dynamic PD", "ROC-AUC": round(ci["dynamic_pd_roc_auc"], 4)},
        ]
    )
    u["tables"]["signals"] = {"title": "Composite vs single signals (holdout)", "df": sig}
    u["charts"].append(
        {
            "key": "signals",
            "title": "ROC-AUC: composite vs single signals",
            "x": list(sig["signal"]),
            "series": [{"name": "ROC-AUC", "data": list(sig["ROC-AUC"])}],
            "y": "ROC-AUC",
        }
    )
    lo, hi = pol["composite_non_inferiority_gap_ci_95"]
    src = f"{base}/src/customer_intelligence_deployment_policy.json"
    u["criteria"] = [
        crit(
            "P12-C1",
            "Profile completeness (no null field)",
            "true",
            pol["profile_completeness_passed"],
            pol["profile_completeness_passed"],
            src,
        ),
        crit(
            "P12-C2",
            "Composite non-inferiority: gap CI lower bound",
            f">= -{ci['tolerance']}",
            f"{lo:.4f}",
            pol["composite_non_inferiority_ci_passed"],
            src,
        ),
        crit(
            "P12-C3",
            "Every unified grade >= 10% of the population",
            "true",
            res["kpi_results"]["min_tier_population_pct"]["passed"],
            res["kpi_results"]["min_tier_population_pct"]["passed"],
            f"{base}/reports/modeling/customer_intelligence_modeling_results.json",
        ),
    ]
    u["bullets"] = [
        f"One unified score (ROC-AUC {pol['reproduced_unified_roc_auc']:.4f}) stays within the documented tolerance of "
        f"the best single signal ({ci['best_single_signal_auc']:.4f}); gap 95% CI {lo:.4f} to {hi:.4f}.",
        "The dollar figure is operational efficiency (one lookup instead of four), designed not to double-count "
        "Problems 9 and 10. The notebook's SMART text quotes the gross figure before hosting cost.",
    ]
    u["assumptions"].append(
        "Minutes saved per lookup, labour cost and hosting cost are ASSUMPTIONS (financial_assumptions.json)."
    )
    u["verdict"] = "RECOMMENDED - every documented gate met"
    return u


def unit13() -> dict:
    u = _base(13)
    base = "13_Problem13_Risk_Adjusted_Profitability_Modeling"
    pol = j(f"{base}/src/profitability_deployment_policy.json")
    res = j(f"{base}/reports/modeling/profitability_modeling_results.json")
    km = res["kpi_results"]["risk_adjustment_materiality"]
    _src(
        u,
        f"{base}/src/profitability_deployment_policy.json",
        f"{base}/reports/modeling/profitability_modeling_results.json",
    )
    _value_kpi(u)
    _kpi(
        u,
        "Spearman(risk, profitability)",
        r4(pol["reproduced_spearman_correlation"]),
        "reproduced holdout; target <= -0.15",
    )
    tiers = pd.DataFrame(res["tier_pl_summary"])
    u["tables"]["tiers"] = {"title": "Profitability tiers (holdout)", "df": tiers}
    u["charts"].append(
        {
            "key": "tiers",
            "title": "Observed default rate by profitability tier",
            "x": list(tiers["tier"]),
            "series": [{"name": "default rate", "data": [round(float(v), 4) for v in tiers["real_default_rate"]]}],
            "y": "default rate",
        }
    )
    src = f"{base}/src/profitability_deployment_policy.json"
    u["criteria"] = [
        crit(
            "P13-C1",
            "Default rate falls Low -> High profitability",
            "true",
            pol["profitability_tier_monotonicity_passed"],
            pol["profitability_tier_monotonicity_passed"],
            src,
        ),
        crit(
            "P13-C2",
            "Risk-adjustment materiality (Spearman, with CI)",
            f"<= {km['threshold']}",
            f"{pol['reproduced_spearman_correlation']:.4f}",
            pol["risk_adjustment_materiality_ci_passed"],
            src,
        ),
        crit(
            "P13-C3",
            "Every profitability tier >= 10% of the population",
            "true",
            res["kpi_results"]["min_tier_population_pct"]["passed"],
            res["kpi_results"]["min_tier_population_pct"]["passed"],
            f"{base}/reports/modeling/profitability_modeling_results.json",
        ),
    ]
    u["bullets"] = [
        "Profitability after PD-adjusted revenue and expected loss ranks customers almost exactly opposite to risk "
        f"(Spearman {pol['reproduced_spearman_correlation']:.4f}).",
        "The benefit targets the High Risk + Low Profitability segment only, so it does not double-count Problems "
        "9-10. "
        "The notebook's SMART text quotes the gross figure before review cost.",
    ]
    u["assumptions"].append("Exposure-reduction rate, review cost and revenue per account are ASSUMPTIONS.")
    u["verdict"] = "RECOMMENDED - every documented gate met"
    return u


def unit14() -> dict:
    u = _base(14)
    d = dash()
    res = j(f"{P14}/reports/modeling/executive_dashboard_modeling_results.json")
    _src(
        u,
        f"{P14}/src/executive_dashboard_data.json",
        f"{P14}/reports/modeling/executive_dashboard_modeling_results.json",
    )
    _kpi(
        u,
        "Total platform net value per cycle",
        money(d["total_platform_net_value_usd"]),
        f"exact ${d['total_platform_net_value_usd']:,.2f}",
        "good",
    )
    _kpi(
        u,
        "Reserve optimization value",
        money(d["reserve_optimization_value_usd"]),
        "Problem 3, reported beside the total",
    )
    _kpi(u, "Problems in the total", str(len(d["included_problems"])), "value-creation problems marked recommended")
    rows = pd.DataFrame(d["rows"])[
        ["problem_number", "problem_name", "category", "financial_value_usd", "recommended_for_production"]
    ]
    rows.insert(
        3, "value per cycle", [money(v) if v == v and v is not None else "N/A" for v in rows["financial_value_usd"]]
    )
    u["tables"]["aggregation"] = {"title": "Problem 14 aggregation (saved)", "df": rows}
    inc = rows[rows["problem_number"].isin(d["included_problems"])]
    u["charts"].append(
        {
            "key": "aggregation",
            "title": "Net value per cycle by problem (USD)",
            "x": [f"P{int(n)}" for n in inc["problem_number"]],
            "series": [
                {"name": "net value per cycle", "data": [round(float(v), 2) for v in inc["financial_value_usd"]]}
            ],
            "y": "USD",
            "log": True,
        }
    )
    src = f"{P14}/reports/modeling/executive_dashboard_modeling_results.json"
    u["criteria"] = [
        crit(
            "P14-C1",
            "Aggregation completeness (13 summaries present)",
            "true",
            res["kpi_results"]["aggregation_completeness"]["passed"],
            res["kpi_results"]["aggregation_completeness"]["passed"],
            src,
        ),
        crit(
            "P14-C2",
            "Aggregation scope (only recommended value creation summed)",
            "true",
            res["kpi_results"]["aggregation_scope_correctness"]["passed"],
            res["kpi_results"]["aggregation_scope_correctness"]["passed"],
            src,
        ),
        crit(
            "P14-C3",
            "Population consistency (Problems 12 and 13)",
            "true",
            res["population_consistency_passed"],
            res["population_consistency_passed"],
            src,
        ),
    ]
    u["bullets"] = [
        f"{len(d['included_problems'])} value-creation problems sum to {money(d['total_platform_net_value_usd'])} "
        "per cycle "
        "(internal management estimate, unaudited).",
        f"Problem 3's reserve accuracy gain ({money(d['reserve_optimization_value_usd'])}) is a different kind of "
        "number "
        "and is never added to the total; Problems 1-2 are foundational.",
    ]
    u["verdict"] = "RECOMMENDED - aggregation gates met"
    return u


BUILDERS = {i: globals()[f"unit{i}"] for i in range(1, 15)}


def units() -> list[dict]:
    out = []
    for n, b in BUILDERS.items():
        u = b()
        tone = u.get("verdict_tone")
        if tone is None:
            fails = sum(c["status"] == "Fail" for c in u["criteria"])
            tone = "good" if not fails else "warning"
        u["verdict_tone"] = tone
        u["criteria_met"] = sum(c["status"] == "Pass" for c in u["criteria"])
        u["criteria_total"] = len(u["criteria"])
        out.append(u)
    return out


# ------------------------------------------------------------------------------------------------ links
FORMATS = [
    ("Interactive HTML", "html", ".html"),
    ("PDF", "pdf", ".pdf"),
    ("Word", "word", ".docx"),
    ("Excel", "excel", ".xlsx"),
    ("PowerPoint", "powerpoint", ".pptx"),
    ("Power BI", "powerbi", ".pbix"),
]


def pack_paths(u_folder: str, code: str) -> dict[str, str]:
    base = f"{u_folder}/reports"
    stem = f"{code}_Executive_Report"
    return {
        "html": f"{base}/html/{stem}.html",
        "pdf": f"{base}/pdf/{stem}.pdf",
        "word": f"{base}/word/{stem}.docx",
        "excel": f"{base}/excel/{stem}.xlsx",
        "powerpoint": f"{base}/powerpoint/{stem}.pptx",
        "powerbi": f"{base}/powerbi/{code}_Power_BI_Dashboard.pbix",
        "powerbi_dir": f"{base}/powerbi",
        "charts": f"{base}/charts",
    }


# ------------------------------------------------------------------------------------------------ feeds
def _hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _tables_json(tables: dict) -> dict:
    return {k: {"title": t["title"], "rows": json.loads(t["df"].to_json(orient="records"))} for k, t in tables.items()}


def truth(u: dict) -> dict:
    """The content every format must carry identically; its hash is the 'same truth' stamp."""
    return {
        "code": u["code"],
        "verdict": u["verdict"],
        "kpis": [{k: v for k, v in kpi.items()} for kpi in u["kpis"]],
        "criteria": u["criteria"],
        "bullets": u["bullets"],
        "findings": u["findings"],
        "tables": _tables_json(u["tables"]),
    }


def criteria_frame(crits: list[dict], unit: str | None = None) -> pd.DataFrame:
    cols = ["id", "criterion", "threshold", "observed", "status", "source"]
    df = pd.DataFrame(crits, columns=cols)
    if unit is not None:
        df.insert(0, "unit", unit)
    return df


def data_source(u: dict | None, sources: list[str]) -> dict:
    files = pd.DataFrame({"item": [f"source {i + 1}" for i in range(len(sources))], "detail": sources})
    about = (
        "Kaggle American Express Default Prediction competition data: anonymised monthly card statements "
        "(customer_ID, statement date and 188 masked D_/S_/P_/B_/R_ features) with a default label. Every figure in "
        "this report is read from the saved notebook results listed below; no raw data is read and no model is re-run."
    )
    facts = [{"label": "Saved result files read", "value": str(len(sources))}]
    if u is not None:
        facts.append(
            {"label": "Criteria", "value": f"{u['criteria_met']} of {u['criteria_total']} {CRITERIA_LABEL} met"}
        )
    return {
        "footer": DATA_FOOTER,
        "about_title": "About the data",
        "about": about,
        "facts": facts,
        "table": pd.concat(
            [
                pd.DataFrame(
                    [
                        {
                            "item": "dataset",
                            "detail": "Kaggle American Express Default Prediction (amex-default-prediction)",
                        },
                        {
                            "item": "licence",
                            "detail": "Kaggle competition rules; the raw data is not redistributed here",
                        },
                    ]
                ),
                files,
            ],
            ignore_index=True,
        ),
    }


def unit_feed(u: dict) -> dict:
    t = truth(u)
    h = _hash(t)
    paths = pack_paths(u["folder"], u["code"])
    crit_df = criteria_frame(u["criteria"])
    tables = ({"criteria": {"title": "Criteria scorecard", "df": crit_df}} if len(crit_df) else {}) | u["tables"]
    sections = [
        {"title": "Headline", "bullets": u["bullets"], "charts": [], "tables": []},
        {
            "title": f"Criteria scorecard - {u['criteria_met']} of {u['criteria_total']} {CRITERIA_LABEL} met",
            "bullets": [
                f"{c['id']} {c['criterion']}: threshold {c['threshold']}, observed {c['observed']} - {c['status']}"
                for c in u["criteria"]
            ]
            or [u.get("no_criteria_note", "No documented pass/fail threshold.")],
            "charts": [],
            "tables": ["criteria"] if len(crit_df) else [],
        },
        {
            "title": "Results from the saved notebook outputs",
            "bullets": [f"{t_['title']}: {len(t_['df'])} rows" for t_ in u["tables"].values()],
            "charts": [str(ROOT / paths["charts"] / f"{u['code']}_{c['key']}.png") for c in u["charts"]],
            "tables": list(u["tables"]),
        },
    ]
    if u["findings"]:
        sections.append(
            {"title": "Findings and source conflicts", "bullets": u["findings"], "charts": [], "tables": []}
        )
    sources = sorted(u["sources"])
    feed = {
        "code": u["code"],
        "title": f"Problem {u['n']}: {u['name']}",
        "subtitle": f"{u['question']} Method: {u['method']}.",
        "verdict": u["verdict"],
        "verdict_tone": u["verdict_tone"],
        "meta": [
            u["phase"].replace(" -- ", ": "),
            "AMEX RiskIQ Enterprise Credit Risk Platform",
            f"same truth sha256 {h[:16]}",
        ],
        "headline": u["bullets"][0],
        "kpis": u["kpis"],
        "sections": sections,
        "tables": tables,
        "assumptions": u["assumptions"]
        + ["Dollar values are internal management estimates from the notebooks' saved results, not audited figures."],
        "footer": [
            DATA_FOOTER,
            f"Same truth: every format of this report is rendered from one feed, content sha256 {h}.",
            f"Generated by scripts/build_exec_reports.py from: {', '.join(sources)}",
        ],
        "capital_note": "",
        "data_source": data_source(u, sources),
        "same_truth_sha256": h,
        "html": {
            "title": f"Problem {u['n']}: {u['name']}",
            "subtitle": f"{u['question']} Method: {u['method']}.",
            "code": u["code"],
            "verdict": u["verdict"],
            "verdict_tone": u["verdict_tone"],
            "meta": [u["phase"].replace(" -- ", ": "), f"same truth sha256 {h[:16]}"],
            "headline": u["bullets"][0],
            "footer": [DATA_FOOTER, f"Same truth: content sha256 {h}."],
            "criteria_lead": (
                f"{u['criteria_met']} of {u['criteria_total']} {CRITERIA_LABEL} met (from saved " "results only)."
            ),
            "chart_lead": "Every chart is drawn from the saved results listed in the data-source section.",
            "criteria": {"cols": list(crit_df.columns), "rows": json.loads(crit_df.to_json(orient="records"))},
            "charts": u["charts"],
            "tables": [
                {
                    "title": t_["title"],
                    "cols": [str(c) for c in t_["df"].columns],
                    "rows": json.loads(t_["df"].to_json(orient="records")),
                }
                for t_ in u["tables"].values()
            ],
        },
        "excel_charts": {
            u["tables"][c["key"]]["title"]: {
                "title": c["title"],
                "y": c.get("y", ""),
                "cat_col": 1,
                "series_cols": [
                    list(u["tables"][c["key"]]["df"].columns).index(col) + 1
                    for col in u["tables"][c["key"]]["df"].columns[1:]
                    if pd.api.types.is_numeric_dtype(u["tables"][c["key"]]["df"][col])
                    and not pd.api.types.is_bool_dtype(u["tables"][c["key"]]["df"][col])
                ][:3],
            }
            for c in u["charts"]
        },
        "_truth": t,
    }
    return feed


def rollup_record(u: dict, feed: dict) -> dict:
    """<unit>_rollup.json: what the roll-up takes from each unit (must equal the unit's own feed)."""
    return {
        "unit": u["code"],
        "problem_number": u["n"],
        "title": u["name"],
        "folder": u["folder"],
        "question": u["question"],
        "method": u["method"],
        "verdict": u["verdict"],
        "recommended_for_production": u["recommended"],
        "value_per_cycle_usd": u["value_usd"],
        "value_per_cycle": money(u["value_usd"]) if u["value_usd"] is not None else "N/A (foundational)",
        "headline_kpi": u["kpis"][0],
        "kpis": u["kpis"],
        "criteria_met": u["criteria_met"],
        "criteria_total": u["criteria_total"],
        "criteria": u["criteria"],
        "findings": u["findings"],
        "same_truth_sha256": feed["same_truth_sha256"],
        "report_pack": pack_paths(u["folder"], u["code"]),
    }


def rollup(us: list[dict], feeds: list[dict]) -> tuple[dict, list[dict]]:
    recs = [rollup_record(u, f) for u, f in zip(us, feeds)]
    met = sum(r["criteria_met"] for r in recs)
    tot = sum(r["criteria_total"] for r in recs)
    d = dash()
    summary = {
        "rollup": "00_Executive_Rollup_Report",
        "criteria_label": CRITERIA_LABEL,
        "criteria_met": f"{met} of {tot}",
        "criteria_met_n": met,
        "criteria_total_n": tot,
        "total_platform_net_value_usd": d["total_platform_net_value_usd"],
        "total_platform_net_value": money(d["total_platform_net_value_usd"]),
        "reserve_optimization_value_usd": d["reserve_optimization_value_usd"],
        "included_problems": d["included_problems"],
        "units": [
            {
                k: r[k]
                for k in (
                    "unit",
                    "problem_number",
                    "title",
                    "verdict",
                    "value_per_cycle_usd",
                    "value_per_cycle",
                    "criteria_met",
                    "criteria_total",
                    "same_truth_sha256",
                )
            }
            for r in recs
        ],
        "open_findings": sum(len(r["findings"]) for r in recs),
    }
    return summary, recs


def rollup_feed(summary: dict, recs: list[dict]) -> dict:
    score = pd.DataFrame(
        [
            {
                "#": r["problem_number"],
                "problem": r["title"],
                "value per cycle": r["value_per_cycle"],
                "headline KPI": f"{r['headline_kpi']['label']}: {r['headline_kpi']['value']}",
                "criteria met": f"{r['criteria_met']} of {r['criteria_total']}",
                "verdict": r["verdict"],
            }
            for r in recs
        ]
    )
    crit_all = pd.concat([criteria_frame(r["criteria"], r["unit"]) for r in recs if r["criteria"]], ignore_index=True)
    findings = pd.DataFrame(
        [{"unit": r["unit"], "finding": f} for r in recs for f in r["findings"]], columns=["unit", "finding"]
    )
    hashes = pd.DataFrame([{"unit": r["unit"], "same truth sha256": r["same_truth_sha256"]} for r in recs])
    vals = pd.DataFrame(
        [
            {"unit": r["unit"], "problem": r["title"], "value per cycle (USD)": r["value_per_cycle_usd"]}
            for r in recs
            if r["problem_number"] in summary["included_problems"]
        ]
    )
    t = {
        "summary": {k: v for k, v in summary.items() if k != "units"},
        "scorecard": json.loads(score.to_json(orient="records")),
        "criteria": json.loads(crit_all.to_json(orient="records")),
        "findings": json.loads(findings.to_json(orient="records")),
        "unit_hashes": json.loads(hashes.to_json(orient="records")),
    }
    h = _hash(t)
    kpis = [
        {
            "label": "Platform net value per cycle",
            "value": summary["total_platform_net_value"],
            "note": (
                f"exact ${summary['total_platform_net_value_usd']:,.2f}; {len(summary['included_problems'])} "
                "problems"
            ),
            "tone": "good",
        },
        {
            "label": "Documented thresholds met",
            "value": summary["criteria_met"],
            "note": "across the 14 problems, from saved results",
            "tone": "good" if summary["criteria_met_n"] == summary["criteria_total_n"] else "warning",
        },
        {
            "label": "Reserve accuracy gain (Problem 3)",
            "value": money(summary["reserve_optimization_value_usd"]),
            "note": "reported beside, never added to, the total",
            "tone": None,
        },
        {
            "label": "Open findings",
            "value": str(summary["open_findings"]),
            "note": "source conflicts to resolve on the laptop",
            "tone": "warning",
        },
    ]
    bullets = [
        f"{len(summary['included_problems'])} recommended value-creation problems sum to "
        f"{summary['total_platform_net_value']} per "
        "cycle (Problem 14 aggregation; internal management estimate, unaudited).",
        f"{summary['criteria_met']} {CRITERIA_LABEL} met across the 14 problems; every unit figure below equals the "
        "unit's own report.",
    ]
    paths = pack_paths(ROLLUP_DIR, "ROLLUP")
    return {
        "code": "ROLLUP",
        "title": "AMEX RiskIQ - Executive Roll-up",
        "subtitle": "Fourteen credit-risk problems on the Kaggle AMEX Default Prediction data, in one executive pack.",
        "verdict": f"{summary['criteria_met']} {CRITERIA_LABEL} met - {summary['total_platform_net_value']} per cycle",
        "verdict_tone": "warning" if summary["criteria_met_n"] < summary["criteria_total_n"] else "good",
        "meta": ["Executive roll-up", "AMEX RiskIQ Enterprise Credit Risk Platform", f"same truth sha256 {h[:16]}"],
        "headline": bullets[0],
        "kpis": kpis,
        "sections": [
            {"title": "Headline", "bullets": bullets, "charts": [], "tables": []},
            *[
                {
                    "title": f"Problem scorecard ({part[0]['problem_number']}-{part[-1]['problem_number']})",
                    "bullets": [
                        f"{r['problem_number']} | {r['title']} | {r['value_per_cycle']} | "
                        f"{r['criteria_met']} of {r['criteria_total']} criteria"
                        for r in part
                    ],
                    "charts": [str(ROOT / paths["charts"] / f"ROLLUP_{chart}.png")],
                    "tables": ["scorecard"] if chart == "value" else [],
                }
                for part, chart in ((recs[:7], "criteria"), (recs[7:], "value"))
            ],
            {
                "title": "Findings and source conflicts",
                "bullets": list(findings["finding"]) or ["none"],
                "charts": [],
                "tables": ["findings"],
            },
        ],
        "tables": {
            "scorecard": {"title": "Problem scorecard", "df": score},
            "criteria": {"title": "Criteria by problem", "df": crit_all},
            "values": {"title": "Value per cycle by problem", "df": vals},
            "findings": {"title": "Findings register", "df": findings},
            "hashes": {"title": "Unit same-truth hashes", "df": hashes},
        },
        "assumptions": [
            "Dollar values are internal management estimates from the notebooks' saved results, not audited figures."
        ],
        "footer": [
            DATA_FOOTER,
            f"Same truth: every format of the roll-up is rendered from one feed, content sha256 {h}.",
            "Generated by scripts/build_exec_reports.py from 00_Executive_Rollup_Report/artifacts/*_rollup.json.",
        ],
        "capital_note": "",
        "data_source": data_source(None, [f"{ROLLUP_DIR}/artifacts/{r['unit']}_rollup.json" for r in recs]),
        "same_truth_sha256": h,
        "html": {
            "title": "AMEX RiskIQ - Executive Roll-up",
            "subtitle": "Fourteen credit-risk problems in one executive pack.",
            "code": "ROLLUP",
            "verdict": (
                f"{summary['criteria_met']} {CRITERIA_LABEL} met - {summary['total_platform_net_value']} per " "cycle"
            ),
            "verdict_tone": "warning" if summary["criteria_met_n"] < summary["criteria_total_n"] else "good",
            "meta": ["Executive roll-up", f"same truth sha256 {h[:16]}"],
            "headline": bullets[0],
            "footer": [DATA_FOOTER, f"Same truth: content sha256 {h}."],
            "criteria_lead": (
                f"{summary['criteria_met']} {CRITERIA_LABEL} met. Use the unit filter to focus on " "problems."
            ),
            "units": [r["unit"] for r in recs],
            "criteria": {"cols": list(crit_all.columns), "rows": json.loads(crit_all.to_json(orient="records"))},
            "charts": [
                {
                    "key": "values",
                    "title": "Net value per cycle by problem (USD, log scale)",
                    "x": list(vals["unit"]),
                    "series": [
                        {"name": "value per cycle", "data": [round(float(v), 2) for v in vals["value per cycle (USD)"]]}
                    ],
                    "log": True,
                    "y": "USD",
                }
            ],
            "tables": [
                {
                    "title": t_["title"],
                    "cols": [str(c) for c in t_["df"].columns],
                    "rows": json.loads(t_["df"].to_json(orient="records")),
                }
                for t_ in (
                    {
                        "title": "Problem scorecard",
                        "df": score.rename(columns={"#": "unit"}).assign(unit=[r["unit"] for r in recs]),
                    },
                    {"title": "Findings register", "df": findings},
                    {"title": "Unit same-truth hashes", "df": hashes},
                )
            ],
        },
        "excel_charts": {
            "Value per cycle by problem": {
                "title": "Net value per cycle (USD)",
                "y": "USD",
                "cat_col": 1,
                "series_cols": [3],
            }
        },
        "_truth": t,
    }
