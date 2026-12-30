"""Cross-format consistency check: every problem's headline KPIs must read the same in every format.

Source of truth = the notebooks' saved results (JSON). For each problem the checker extracts the text of every report
(PDF via pypdf, PPTX via python-pptx, DOCX via python-docx, XLSX via openpyxl cell values, HTML visible text and
embedded data), the problem's README.md and MODEL_CARD.md, the root README and the website, and for each KPI decides:

    MATCH     the value appears, formatted the way the reports format it (0.9265, 96.3%, $4,898,250, $4.90M ...)
    MISSING   the value does not appear in that file (reported; fails only for a headline KPI in a required format)
    CONFLICT  the KPI's label is followed by a different number, or a status/description contradicts the saved result

The roll-up (00_Executive_Rollup_Report and Problem 14's reports) must carry every problem's own figure. A CONFLICT
fails the run (exit 1) unless the file is listed in scripts/consistency_pending.json - reports whose root fix needs a
notebook re-run on the author's machine (raw Kaggle data / local artifacts); those are shown as PENDING with the
notebook to run, never silently hidden.

    python scripts/check_report_consistency.py            # writes reports/consistency_report.md
    python scripts/check_report_consistency.py --check    # CI: also fail if that file is out of date
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "consistency_report.md"
PENDING = ROOT / "scripts" / "consistency_pending.json"
P14 = "14_Problem14_Executive_Decision_Support_Dashboard"
SUFFIXES = (".html", ".pdf", ".pptx", ".docx", ".xlsx")


def _j(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------------ KPI model
@dataclass
class KPI:
    name: str
    value: float
    kind: str  # money | ratio | pct | multiple
    label: str = ""  # regex of the label that precedes the value in reports ("" = presence only)
    headline: bool = False
    source: str = ""
    required: tuple = ()  # "fi": must appear in the problem's own financial-impact reports; "rollup": in the roll-up

    def renderings(self) -> list[str]:
        v = self.value
        if self.kind == "money":
            out = [f"${v:,.2f}", f"${v:,.0f}", f"{v:,.0f}", repr(float(v)), f"{v:.2f}"]
            if abs(v) >= 1e5:
                out.append(f"{v:.0f}")  # raw numbers stored by the workbooks and the dashboards' embedded data
            for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
                if abs(v) >= div:
                    out += [f"${v / div:.2f}{suf}", f"${v / div:.1f}{suf}"]
                    break
            return out
        if self.kind == "pct":  # value already in percent
            return [f"{v:.1f}%", f"{v:.2f}%", f"{v:.1f} %"]
        if self.kind == "multiple":
            return [f"{v:.2f}x", f"{v:.1f}x", f"{v:.3f}x", f"{v:.2f}"]
        base = [f"{v:.4f}", f"{v:.3f}", repr(float(v))]
        return base + ([f"{v * 100:.1f}%", f"{v:.2f}"] if abs(v) < 1 else [f"{v:.2f}"])


@dataclass
class Problem:
    number: int
    name: str
    folder: str
    kpis: list[KPI] = field(default_factory=list)
    recommended: bool | None = None


NUM = r"(-?\$?\d[\d,]*(?:\.\d+)?(?:\s?[KMB](?![a-z]))?%?(?:x(?![a-z]))?)"


def parse(tok: str) -> tuple[float, float, bool]:
    """(value, rounding tolerance, is_percent) of a number token as printed."""
    t = tok.replace(" ", "").upper().replace("X", "x")
    if not re.search(r"\d", t):
        return float("nan"), 0.0, False
    pct = t.endswith("%")
    t = t.rstrip("%x").replace("$", "").replace(",", "")
    mult = 1.0
    if t and t[-1] in "KMB":
        mult = {"K": 1e3, "M": 1e6, "B": 1e9}[t[-1]]
        t = t[:-1]
    dec = len(t.split(".")[1]) if "." in t else 0
    return float(t) * mult, 0.5 * 10 ** (-dec) * mult + 1e-9, pct


def agrees(kpi: KPI, tok: str) -> bool:
    val, tol, pct = parse(tok)
    if val != val:
        return True
    target = kpi.value
    if kpi.kind == "ratio" and pct:
        target = kpi.value * 100
    if kpi.kind == "money" and "$" not in tok and abs(val) < 1000:
        return True  # a small bare number next to a money label is a count or a percentage, not the money value
    src = repr(float(kpi.value))
    src_dec = len(src.split(".")[1]) if "." in src and "e" not in src else 12
    src_tol = 0.5 * 10 ** (-src_dec) * (100 if kpi.kind == "ratio" and pct else 1)
    return abs(val - target) <= max(tol, src_tol) * 1.0001


def problems() -> list[Problem]:
    dash = _j(f"{P14}/src/executive_dashboard_data.json")
    rows = {r["problem_number"]: r for r in dash["rows"]}
    folders = {int(p.name[:2]): p.name for p in ROOT.glob("[01][0-9]_Problem*") if p.is_dir()}
    p2 = _j("02_Problem2_Risk_Tier_Classification/docs/risk_tier_rollup.json")["at_a_glance"]
    p3 = _j("03_Problem3_Expected_Credit_Loss_IFRS9_CECL/artifacts/notebook_31_summary.json")
    p4 = _j("04_Problem4_Delinquency_Escalation_Loss_Severity/reports/lgd_modeling/tier_validation_summary.json")
    p5 = _j("05_Problem5_Early_Payment_Default_Detection/reports/modeling/early_window_modeling_results.json")[
        "results_by_k"
    ]["3"]
    p6 = _j(
        "06_Problem6_Dynamic_Behavioral_Credit_Scoring/reports/modeling/"
        "dynamic_behavioral_scoring_modeling_results.json"
    )["results_by_w"]["3"]
    p7 = _j("07_Problem7_Early_Warning_System/src/early_warning_deployment_policy.json")["winning_candidate_metrics"]
    p8 = _j("08_Problem8_Roll_Rate_Modeling/reports/modeling/roll_rate_modeling_results.json")
    p9 = _j("09_Problem9_Collections_Optimization/src/collections_deployment_policy.json")
    p11 = _j("11_Problem11_Real_Time_Portfolio_Monitoring/src/portfolio_monitoring_deployment_policy.json")
    p12 = _j("12_Problem12_360_Customer_Intelligence/reports/modeling/customer_intelligence_modeling_results.json")
    NB = r"(?<!annual )(?<!gross )net benefit\s*(?:per cycle|/\s*cycle)(?:\s*\(usd\)|\s*usd)?"
    LP = r"(?<!gross )loss prevented\s*(?:per cycle|/\s*cycle)(?:\s*usd)?"
    fin = {n: rows[n]["financial_value_usd"] for n in rows}
    spec: dict[int, list[KPI]] = {
        1: [
            KPI(
                "Champion holdout AUC",
                p2["champion_holdout_auc"],
                "ratio",
                r"champion[^\n|]{0,30}holdout (?:ROC-)?AUC",
                True,
                "02_.../docs/risk_tier_rollup.json (Notebook 05)",
            ),
            KPI(
                "Champion AMEX metric",
                p2["champion_holdout_amex_metric"],
                "ratio",
                r"holdout amex metric",
                False,
                "02_.../docs/risk_tier_rollup.json",
            ),
        ],
        2: [
            KPI("Cramer's V", p2["cramers_v"], "ratio", r"cram[eé]r'?s v", True, "docs/risk_tier_rollup.json"),
            KPI(
                "Spearman(tier, default)",
                rows[2]["model_quality_value"],
                "ratio",
                r"spearman\(tier",
                False,
                "14_.../executive_dashboard_data.json",
            ),
        ],
        3: [
            KPI(
                "ECL IFRS9",
                p3["total_ecl_ifrs9_usd"],
                "money",
                r"ifrs ?9 ecl|ecl[^\n|]{0,6}ifrs ?9",
                True,
                "artifacts/notebook_31_summary.json",
            ),
            KPI(
                "ECL CECL",
                p3["total_ecl_cecl_usd"],
                "money",
                r"cecl ecl|ecl[^\n|]{0,6}cecl",
                True,
                "artifacts/notebook_31_summary.json",
            ),
            KPI(
                "Reserve accuracy gain",
                fin[3],
                "money",
                r"reserve accuracy gain",
                True,
                "14_.../executive_dashboard_data.json",
                required=("fi", "rollup"),
            ),
        ],
        4: [
            KPI(
                "Loss prevented per cycle",
                fin[4],
                "money",
                LP,
                True,
                "artifacts/notebook_29_summary.json",
                required=("fi", "rollup"),
            ),
            KPI(
                "Severe-to-Low default ratio",
                p4["severe_to_low_ratio"],
                "multiple",
                r"severe[- ]to[- ]low[^\n|]{0,25}ratio",
                False,
                "reports/lgd_modeling/tier_validation_summary.json",
            ),
        ],
        5: [
            KPI(
                "Loss prevented per cycle",
                fin[5],
                "money",
                LP,
                True,
                "artifacts/notebook_37_summary.json",
                required=("fi", "rollup"),
            ),
            KPI(
                "Holdout AUC (K=3)",
                p5["holdout_auc"],
                "ratio",
                r"holdout auc(?! 95)",
                True,
                "reports/modeling/early_window_modeling_results.json",
            ),
            KPI(
                "AUC retention",
                p5["auc_retention_pct_of_full_history"],
                "pct",
                r"auc[- ]retention(?! kpi)",
                False,
                "reports/modeling/early_window_modeling_results.json",
            ),
        ],
        6: [
            KPI(
                "Net benefit per cycle",
                fin[6],
                "money",
                NB,
                True,
                "14_.../executive_dashboard_data.json",
                required=("fi", "rollup"),
            ),
            KPI(
                "Holdout AUC (W=3)",
                p6["holdout_auc"],
                "ratio",
                r"holdout auc-roc(?! 95)",
                True,
                "reports/modeling/dynamic_behavioral_scoring_modeling_results.json",
            ),
            KPI(
                "Defaulter capture rate",
                rows[6]["model_quality_value"],
                "ratio",
                r"defaulter capture rate",
                False,
                "14_.../executive_dashboard_data.json",
            ),
        ],
        7: [
            KPI(
                "Net benefit per cycle",
                fin[7],
                "money",
                NB,
                True,
                "14_.../executive_dashboard_data.json",
                required=("fi", "rollup"),
            ),
            KPI(
                "Default-rate lift",
                p7["default_rate_lift"],
                "multiple",
                r"default[- ]rate lift(?: point estimate)?(?! 95| kpi)",
                True,
                "src/early_warning_deployment_policy.json",
            ),
            KPI(
                "Alert capture rate",
                rows[7]["model_quality_value"],
                "ratio",
                r"defaulter capture rate",
                False,
                "14_.../executive_dashboard_data.json",
            ),
        ],
        8: [
            KPI(
                "Net benefit per cycle",
                fin[8],
                "money",
                NB,
                True,
                "14_.../executive_dashboard_data.json",
                required=("fi", "rollup"),
            ),
            KPI(
                "Severe-to-Low default ratio",
                p8["severe_to_low_default_rate_ratio"],
                "multiple",
                r"severe[- ]to[- ]low[^\n|]{0,25}ratio(?! 95)",
                False,
                "reports/modeling/roll_rate_modeling_results.json",
            ),
        ],
        9: [
            KPI(
                "Net benefit per cycle",
                fin[9],
                "money",
                NB,
                True,
                "14_.../executive_dashboard_data.json",
                required=("fi", "rollup"),
            ),
            KPI(
                "Propensity model ROC-AUC",
                p9["reproduced_holdout_roc_auc"],
                "ratio",
                r"holdout roc-auc(?! 95)",
                True,
                "src/collections_deployment_policy.json",
            ),
        ],
        10: [
            KPI(
                "Net benefit per cycle",
                fin[10],
                "money",
                NB,
                True,
                "14_.../executive_dashboard_data.json",
                required=("rollup",),
            ),
            KPI(
                "Gross annual value (= per cycle x 12)",
                round(fin[10] * 12, 2),
                "money",
                r"total gross annual value",
                True,
                "14_.../executive_dashboard_data.json x 12 cycles",
                required=("fi",),
            ),
        ],
        11: [
            KPI(
                "Net benefit per cycle",
                fin[11],
                "money",
                NB,
                True,
                "14_.../executive_dashboard_data.json",
                required=("fi", "rollup"),
            ),
            KPI(
                "Cohort default-rate lift",
                p11["winning_candidate_metrics"]["default_rate_lift"],
                "multiple",
                r"default[- ]rate lift(?: point estimate)?(?! 95| kpi)",
                False,
                "src/portfolio_monitoring_deployment_policy.json",
            ),
        ],
        12: [
            KPI(
                "Net benefit per cycle",
                fin[12],
                "money",
                NB,
                True,
                "14_.../executive_dashboard_data.json",
                required=("fi", "rollup"),
            ),
            KPI(
                "Composite ROC-AUC",
                rows[12]["model_quality_value"],
                "ratio",
                r"unified roc-auc|composite (?:roc-)?auc",
                True,
                "14_.../executive_dashboard_data.json",
            ),
            KPI(
                "Best single-signal AUC",
                p12["kpi_results"]["composite_non_inferiority"]["best_single_signal_auc"],
                "ratio",
                r"best single[- ]signal (?:roc-)?auc",
                False,
                "reports/modeling/customer_intelligence_modeling_results.json",
            ),
        ],
        13: [
            KPI(
                "Net benefit per cycle",
                fin[13],
                "money",
                NB,
                True,
                "14_.../executive_dashboard_data.json",
                required=("fi", "rollup"),
            ),
            KPI(
                "Spearman(risk, profitability)",
                rows[13]["model_quality_value"],
                "ratio",
                r"spearman correlation(?! 95)",
                True,
                "14_.../executive_dashboard_data.json",
            ),
        ],
        14: [
            KPI(
                "Total platform net value per cycle",
                dash["total_platform_net_value_usd"],
                "money",
                r"(?:total )?platform net value(?: per cycle| / cycle)?",
                True,
                "14_.../executive_dashboard_data.json",
                required=("fi",),
            ),
            KPI(
                "Reserve optimization value",
                dash["reserve_optimization_value_usd"],
                "money",
                "",
                False,
                "14_.../executive_dashboard_data.json",
            ),
        ],
    }
    out = []
    for n, kpis in spec.items():
        name = rows[n]["problem_name"] if n in rows else "Executive Decision Support Dashboard"
        rec = rows[n]["recommended_for_production"] if n in rows else True
        out.append(Problem(n, name, folders[n], kpis, rec))
    return out


# ------------------------------------------------------------------------------------------------ text extraction
@lru_cache(maxsize=None)
def text_of(path: Path) -> str:
    s = path.suffix.lower()
    if s == ".pdf":
        from pypdf import PdfReader

        return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(path)).pages)
    if s == ".pptx":
        from pptx import Presentation

        out = []
        for slide in Presentation(str(path)).slides:
            for sh in slide.shapes:
                if sh.has_text_frame:
                    out.append(sh.text_frame.text)
                if getattr(sh, "has_table", False) and sh.has_table:
                    out += [" | ".join(c.text for c in r.cells) for r in sh.table.rows]
        return "\n".join(out)
    if s == ".docx":
        import docx

        d = docx.Document(str(path))
        out = [p.text for p in d.paragraphs]
        for t in d.tables:
            out += [" | ".join(c.text for c in r.cells) for r in t.rows]
        return "\n".join(out)
    if s == ".xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
        out = []
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                cells = []
                for v in row:
                    if v is None:
                        cells.append("")
                    elif isinstance(v, float):
                        cells.append(repr(v))
                    else:
                        cells.append(str(v))
                out.append(" | ".join(cells))
        return "\n".join(out)
    if s in (".html", ".md"):
        raw = path.read_text(encoding="utf-8", errors="ignore")
        if s == ".md":
            # "Historical record" subsections are dated provenance, not current claims: they are not checked
            return re.sub(r"(?ms)^(#{2,4}) [^\n]*historical record[^\n]*\n.*?(?=^#{2,4} |\Z)", "", raw, flags=re.I)
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(raw, "html.parser")
        for st in soup(["style"]):
            st.decompose()
        scripts = " ".join(sc.string or "" for sc in soup(["script"]) if not sc.get("src"))
        return soup.get_text(" ") + "\n" + scripts  # visible text plus the data the dashboard's scripts render
    return ""


def norm(t: str) -> str:
    return re.sub(r"[ \t\u00a0]+", " ", t.replace("\u2013", "-").replace("\u2014", "-"))


# ------------------------------------------------------------------------------------------------ checks
def files_for(p: Problem) -> list[Path]:
    base = ROOT / p.folder
    files = sorted(f for f in (base / "reports").rglob("*") if f.suffix in SUFFIXES and f.is_file())
    files += [f for f in (base / "README.md", base / "MODEL_CARD.md") if f.exists()]
    return files


def rollup_files() -> list[Path]:
    base = ROOT / "00_Executive_Rollup_Report"
    pack = sorted(f for f in (base / "reports").rglob("*") if f.suffix in SUFFIXES and f.is_file())
    return sorted(f for f in base.glob("*") if f.suffix in SUFFIXES) + pack + [base / "README.md"]


def fmt_of(path: Path) -> str:
    if path.name in ("README.md", "MODEL_CARD.md"):
        return path.name
    return {".html": "HTML", ".pdf": "PDF", ".pptx": "PPTX", ".docx": "DOCX", ".xlsx": "XLSX"}[path.suffix]


def check_kpi(kpi: KPI, text: str) -> tuple[str, str]:
    t = norm(text)
    low = t.lower()
    conflicts = []
    if kpi.label:
        for m in re.finditer(
            "(?:" + kpi.label + ")" + r"(?:\s*\([^)\n]{0,40}\))?[\s|:=]*" + NUM + r"(?!\s*%?\s*CI)", low, flags=re.I
        ):
            tok = m.group(1).upper().replace("X", "x")
            if not agrees(kpi, tok):
                conflicts.append(tok.strip())
    if conflicts:
        return "CONFLICT", ", ".join(sorted(set(conflicts))[:3])
    hit = [r for r in kpi.renderings() if r in t]
    if not hit and kpi.kind == "ratio":  # full precision as stored by the workbooks
        hit = [r for r in (repr(kpi.value), f"{kpi.value:.6f}") if r in t]
    return ("MATCH", hit[0]) if hit else ("MISSING", "")


NAMES: list[str] = []


def windows(p: Problem, text: str, width: int) -> list[str]:
    """Text right after each mention of the problem's name (whitespace collapsed, so PDF line breaks inside a name
    do not hide it), cut at the next table row or the next other problem's name."""
    flat = re.sub(r"\s+", " ", norm(text).lower())
    out = []
    others = [re.escape(n.lower()) for n in NAMES if n != p.name]
    stop = re.compile(r" \| ?\d{1,2} ?\| |problem \d{1,2}\b|\}\]|\bconst " + ("|" + "|".join(others) if others else ""))
    for m in re.finditer(re.escape(p.name.lower()), flat):
        w = flat[m.end() : m.end() + width]
        cut = stop.search(w)
        out.append(w[: cut.start()] if cut else w)
    return out


def check_rollup(p: Problem, kpi: KPI, text: str) -> tuple[str, str]:
    """In the roll-up, the README and the site every problem sits in its own row or card: take the first figure of the
    KPI's kind after the problem's name (same row) and compare; otherwise fall back to presence."""
    t = norm(text)
    conflicts = []
    pat = r"\$\d[\d,]*(?:\.\d+)?(?:\s?[kmb](?![a-z]))?" if kpi.kind == "money" else r"(?<![\d.])-?\d\.\d{3,}"
    for window in windows(p, text, 400):
        toks = [m.group(0) for m in re.finditer(pat, window)]
        if toks and not any(agrees(kpi, tk.upper()) for tk in toks):
            conflicts.append(toks[0].strip())
    if conflicts:
        return "CONFLICT", ", ".join(sorted(set(conflicts))[:3])
    hit = [r for r in kpi.renderings() if r in t]
    return ("MATCH", hit[0]) if hit else ("MISSING", "")


# which of a problem's KPIs the roll-up row carries (index into its KPI list)
ROLLUP_KPI = {2: 1, 3: 2}


def check_own_status(p: Problem, text: str) -> tuple[str, str]:
    """A problem's own README / model card must state the saved production recommendation."""
    low = norm(text).lower()
    if p.recommended is True and re.search(r"deployment status[^\n]{0,40}not recommended", low):
        return "CONFLICT", "states NOT recommended; saved result: recommended"
    return "MATCH", ""


def check_status(p: Problem, text: str) -> tuple[str, str]:
    """A recommended problem must not be described as NOT recommended / excluded next to its own name."""
    if p.recommended is not True:
        return "MATCH", ""
    for window in windows(p, text, 260):
        if re.search(r"not recommended for production|excluded from the platform", window):
            return "CONFLICT", "described as NOT recommended / excluded"
    return "MATCH", ""


def run() -> tuple[list[dict], dict]:
    pending = json.loads(PENDING.read_text(encoding="utf-8")) if PENDING.exists() else {}
    rows: list[dict] = []
    probs = problems()
    NAMES[:] = [p.name for p in probs]
    roll = rollup_files() + sorted(f for f in (ROOT / P14 / "reports").rglob("*") if f.suffix in SUFFIXES)
    for p in probs:
        targets = [(f, False) for f in files_for(p)]
        if p.number != 14:
            targets += [(f, True) for f in roll]
        targets += [(ROOT / "README.md", True), (ROOT / "index.html", True)]
        for f, is_roll in targets:
            rel = f.relative_to(ROOT).as_posix()
            text = text_of(f)
            kpis = p.kpis
            if is_roll:  # the roll-up and the root README/site carry one figure per problem
                kpis = [p.kpis[ROLLUP_KPI.get(p.number, 0)]] + ([] if p.number != 14 else p.kpis[1:])
            for k in kpis:
                st, detail = check_rollup(p, k, text) if is_roll and p.number != 14 else check_kpi(k, text)
                rows.append(
                    {
                        "problem": p.number,
                        "kpi": k.name,
                        "file": rel,
                        "format": fmt_of(f),
                        "status": st,
                        "detail": detail,
                        "headline": k.headline,
                        "rollup": is_roll,
                    }
                )
            if not is_roll and f.suffix == ".md":
                st, detail = check_own_status(p, text)
                rows.append(
                    {
                        "problem": p.number,
                        "kpi": "Production status",
                        "file": rel,
                        "format": fmt_of(f),
                        "status": st,
                        "detail": detail,
                        "headline": True,
                        "rollup": False,
                    }
                )
            if is_roll and f.name != "index.html" and f != ROOT / "README.md":
                st, detail = check_status(p, text)
                rows.append(
                    {
                        "problem": p.number,
                        "kpi": "Production status",
                        "file": rel,
                        "format": fmt_of(f),
                        "status": st,
                        "detail": detail,
                        "headline": True,
                        "rollup": True,
                    }
                )
    req = {(p.number, k.name): k.required for p in probs for k in p.kpis}
    for r in rows:
        need = req.get((r["problem"], r["kpi"]), ())
        fi = "financial_impact" in r["file"] or "executive_reports" in r["file"]
        own_fi = fi and r["file"].startswith(next(p.folder for p in probs if p.number == r["problem"]))
        in_roll = r["rollup"] and r["format"] in ("DOCX", "PDF", "PPTX", "XLSX", "HTML") and r["file"] != "index.html"
        if r["status"] == "MISSING" and (("fi" in need and own_fi) or ("rollup" in need and in_roll)):
            r["status"] = "MISSING-REQUIRED"
    for r in rows:
        entry = pending.get(r["file"]) if not r["file"].startswith("_") else None
        if r["status"] in ("CONFLICT", "MISSING-REQUIRED") and entry and r["kpi"] in entry["kpis"]:
            r["status"] = "PENDING"
            r["detail"] += f" - regenerate on the laptop: {entry['regenerate']}"
    return rows, pending


def report(rows: list[dict], pending: dict | None = None) -> str:
    from collections import Counter, defaultdict

    lines = [
        "# Cross-format consistency report",
        "",
        "Generated by `scripts/check_report_consistency.py` (CI runs it).",
        "Source of truth: the notebooks' saved results.",
        "MATCH = value present as reported; MISSING = not in that file;",
        "CONFLICT = a different number or a contradicting",
        "status next to the KPI's label; PENDING = a CONFLICT whose root fix needs a notebook re-run on the author's",
        "machine (listed in `scripts/consistency_pending.json` with the notebook to run).",
        "",
        "## Summary per problem",
        "",
        "| Problem | Files checked | Formats | MATCH | MISSING | MISSING-REQUIRED | CONFLICT | PENDING |",
        "|---|---|---|---|---|---|---|---|",
    ]
    by = defaultdict(list)
    for r in rows:
        by[r["problem"]].append(r)
    for n in sorted(by):
        c = Counter(r["status"] for r in by[n])
        own = [r for r in by[n] if not r["rollup"]]
        fmts = sorted({r["format"] for r in own})
        lines.append(
            f"| {n} | {len({r['file'] for r in own})} own + roll-up | {', '.join(fmts)} | "
            f"{c['MATCH']} | {c['MISSING']} | "
            f"{c['MISSING-REQUIRED']} | {c['CONFLICT']} | {c['PENDING']} |"
        )
    lines += [
        "",
        "## Conflicts and pending regenerations",
        "",
        "| Problem | KPI | File | Status | Found |",
        "|---|---|---|---|---|",
    ]
    bad = [r for r in rows if r["status"] in ("CONFLICT", "PENDING", "MISSING-REQUIRED")]
    lines += [f"| {r['problem']} | {r['kpi']} | `{r['file']}` | {r['status']} | {r['detail']} |" for r in bad] or [
        "| - | - | - | - | none |"
    ]
    notes = (pending or {}).get("_source_conflicts", [])
    if notes:
        lines += ["", "## Known conflicts inside the saved results (not fixable without a notebook re-run)", ""]
        lines += [f"- {n}" for n in notes]
    lines += [
        "",
        "## Headline KPIs by format",
        "",
        "| Problem | KPI | File | Status | Rendered as |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {r['problem']} | {r['kpi']} | `{r['file']}` | {r['status']} | {r['detail']} |"
        for r in rows
        if r["headline"] and r["status"] != "CONFLICT" and r["kpi"] != "Production status"
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="also fail if reports/consistency_report.md is out of date")
    a = ap.parse_args()
    rows, pending = run()
    text = report(rows, pending)
    conflicts = [r for r in rows if r["status"] in ("CONFLICT", "MISSING-REQUIRED")]
    if a.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("out of date: reports/consistency_report.md (run: python scripts/check_report_consistency.py)")
            return 1
    else:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(text, encoding="utf-8")
    from collections import Counter

    c = Counter(r["status"] for r in rows)
    print(f"{len(rows)} checks: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
    for r in conflicts:
        print(f"{r['status']} problem {r['problem']} {r['kpi']} in {r['file']}: {r['detail']}")
    return 1 if conflicts else 0


if __name__ == "__main__":
    sys.exit(main())
