"""Every problem's headline KPIs read the same in every report format, the roll-up carries each problem's own figure,
and the committed consistency report is current (scripts/check_report_consistency.py)."""

from __future__ import annotations

import subprocess
import sys

from conftest import ROOT


def test_no_unresolved_conflicts_and_report_is_current():
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts/check_report_consistency.py"), "--check"], capture_output=True, text=True
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_checker_flags_a_contradicting_value():
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_report_consistency as c

    kpi = c.KPI("Net benefit per cycle", 2912145.0, "money", r"net benefit\s*(?:per cycle|/\s*cycle)")
    assert c.check_kpi(kpi, "Net Benefit / Cycle $2,912,145")[0] == "MATCH"
    assert c.check_kpi(kpi, "Net Benefit / Cycle $2.91M")[0] == "MATCH"
    assert c.check_kpi(kpi, "Net Benefit / Cycle $4,224,135")[0] == "CONFLICT"
    assert c.check_kpi(kpi, "nothing here")[0] == "MISSING"
    auc = c.KPI("AUC", 0.9265274920113401, "ratio", r"holdout auc(?! 95)")
    assert c.check_kpi(auc, "Holdout AUC (reproduced) | 0.9265 | Holdout AUC 95% CI lower bound | 0.9248")[0] == "MATCH"
    assert c.check_kpi(auc, "Holdout AUC | 0.9300")[0] == "CONFLICT"


def test_every_pending_entry_names_the_notebooks_to_rerun():
    import json

    pending = json.loads((ROOT / "scripts/consistency_pending.json").read_text())
    for f, entry in pending.items():
        if f.startswith("_"):
            continue
        assert (ROOT / f).exists(), f
        assert "Notebook" in entry["regenerate"] and entry["kpis"]
