"""The executive report packs (one feed -> Word, Excel, PowerPoint, PDF, HTML, Power BI) for every problem and the
roll-up: every format is written, every format carries the same content hash, the roll-up equals the units, and
criteria come from the saved results (scripts/build_exec_reports.py, src/reporting/amex_feeds.py)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT / "src" / "reporting"))
sys.path.insert(0, str(ROOT / "scripts"))

pytest.importorskip("matplotlib")
pytest.importorskip("docx")
pytest.importorskip("pptx")
pytest.importorskip("openpyxl")
pytest.importorskip("pypdf")


@pytest.fixture(scope="module")
def built():
    import amex_feeds as F

    us = F.units()
    feeds = [F.unit_feed(u) for u in us]
    summary, recs = F.rollup(us, feeds)
    return F, us, feeds, summary, recs


def test_committed_packs_are_current():
    for script in ("build_exec_reports.py", "build_governance.py"):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / script), "--check"], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr


def test_render_writes_every_format_with_one_hash(tmp_path, built):
    import build_exec_reports as B
    from check_report_consistency import text_of

    F, us, feeds, summary, recs = built
    u, feed = next((u, f) for u, f in zip(us, feeds) if u["code"] == "P05")
    # absolute paths: the renderer joins them onto the repository root, which leaves an absolute path unchanged
    p = {k: str(tmp_path / v.split("/reports/", 1)[1]) for k, v in F.pack_paths(u["folder"], u["code"]).items()}
    B.render(feed, p)
    h = feed["same_truth_sha256"]
    for key in ("word", "excel", "powerpoint", "pdf"):
        text = "".join(text_of(Path(p[key])).split())
        assert h[:16] in text, key
    html = Path(p["html"]).read_text(encoding="utf-8")
    assert h in html and "echarts" in html.lower()
    pbi = Path(p["powerbi_dir"])
    assert (pbi / f"{u['code']}_PowerBI_build_guide.md").exists()
    assert (pbi / "data" / f"{u['code']}_kpis.csv").exists()
    assert (pbi / "data" / f"{u['code']}_criteria.csv").exists()
    assert "PLACEHOLDER" in (pbi / f"{u['code']}_PowerBI_build_guide.md").read_text(encoding="utf-8")


def test_committed_formats_share_the_unit_hash(built):
    from check_report_consistency import text_of

    F, us, feeds, summary, recs = built
    for u, f in zip(us, feeds):
        p = F.pack_paths(u["folder"], u["code"])
        seen = set()
        for key in ("word", "excel", "powerpoint", "pdf"):
            flat = "".join(text_of(ROOT / p[key]).split())
            seen |= {f["same_truth_sha256"][:16]} if f["same_truth_sha256"][:16] in flat else {"missing:" + key}
        assert seen == {f["same_truth_sha256"][:16]}, (u["code"], seen)
        assert f["same_truth_sha256"] in (ROOT / p["html"]).read_text(encoding="utf-8")


def test_rollup_equals_units(built):
    F, us, feeds, summary, recs = built
    saved = json.loads((ROOT / "00_Executive_Rollup_Report/artifacts/rollup_summary.json").read_text())
    for u, f, r in zip(us, feeds, recs):
        disk = json.loads((ROOT / f"00_Executive_Rollup_Report/artifacts/{u['code']}_rollup.json").read_text())
        own = json.loads((ROOT / u["folder"] / "artifacts" / f"{u['code']}_report_feed.json").read_text())
        assert disk["kpis"] == own["kpis"] == u["kpis"]
        assert disk["criteria"] == own["criteria"]
        assert disk["same_truth_sha256"] == own["same_truth_sha256"] == f["same_truth_sha256"]
        assert disk["value_per_cycle_usd"] == u["value_usd"]
    assert saved["criteria_met_n"] == sum(u["criteria_met"] for u in us)
    assert saved["criteria_total_n"] == sum(u["criteria_total"] for u in us)
    dash = json.loads(
        (ROOT / "14_Problem14_Executive_Decision_Support_Dashboard/src/executive_dashboard_data.json").read_text()
    )
    assert saved["total_platform_net_value_usd"] == dash["total_platform_net_value_usd"]
    included = sum(r["financial_value_usd"] for r in dash["rows"] if r["problem_number"] in dash["included_problems"])
    assert round(included, 2) == round(saved["total_platform_net_value_usd"], 2)


def test_criteria_come_from_saved_results(built):
    F, us, feeds, summary, recs = built
    by = {u["code"]: u for u in us}
    pol = json.loads((ROOT / "10_Problem10_Credit_Line_Management/src/credit_line_deployment_policy.json").read_text())
    c2 = next(c for c in by["P10"]["criteria"] if c["id"] == "P10-C2")
    assert (c2["status"] == "Pass") == pol["trend_coherence_ci_passed"]
    # validation-table rows marked "reported" are reporting requirements, not gates
    assert all("reported" not in c["threshold"].lower() for u in us for c in u["criteria"])
    assert by["P01"]["criteria"] == [] and by["P01"]["no_criteria_note"]


def test_money_shorthand():
    import amex_feeds as F

    assert F.money(432132848.85) == "$432.13M"
    assert F.money(315820.0) == "$315.8K"
    assert F.money(5185594186.2) == "$5.19B"
