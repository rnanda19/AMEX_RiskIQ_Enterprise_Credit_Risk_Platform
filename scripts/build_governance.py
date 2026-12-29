"""Build the governance pack (governance/) and the platform config (config/) from what the repository contains.

Pattern from Corporate Credit Risk IQ's governance/ folder. Every row comes from a committed file (saved results,
policies, fingerprints, requirements, the platform CHANGELOG); nothing needs the raw Kaggle data except the data
provenance hashes, which are marked "pending laptop run" with the command that fills them.

    python scripts/build_governance.py           # write governance/*.{json,csv} and config/*.json
    python scripts/build_governance.py --check   # CI: fail if any of them is out of date
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "reporting"))
sys.path.insert(0, str(ROOT / "scripts"))

import amex_feeds as F  # noqa: E402
from platform_services import SERVICES  # noqa: E402

GOV, CFG = ROOT / "governance", ROOT / "config"
KAGGLE = "https://www.kaggle.com/competitions/amex-default-prediction"
PREFIX = {
    "D": "Delinquency variable",
    "S": "Spend variable",
    "P": "Payment variable",
    "B": "Balance variable",
    "R": "Risk variable",
}
TRANSFORM = {
    "last": "value on the customer's latest statement",
    "trend_delta": "latest minus first statement value",
    "trend_slope": "least-squares slope over the customer's statements",
}


def _csv(rows: list[dict], cols: list[str]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c, "") for c in cols})
    return buf.getvalue()


def _json(o) -> str:
    return json.dumps(o, indent=2, sort_keys=True, default=str) + "\n"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def artifacts_of(folder: str) -> list[dict]:
    out = []
    for p in sorted((ROOT / folder).rglob("*.sha256")):
        target = p.with_suffix("")
        if not target.exists():
            continue
        recorded = p.read_text(encoding="utf-8").split()[0]
        out.append({"file": F.rel(target), "sha256": sha(target), "sidecar_matches": recorded == sha(target)})
    return out


def inventory(us: list[dict]) -> dict:
    svc = {s["problem"]: s for s in SERVICES}
    models = []
    for u in us:
        s = svc.get(u["n"], {})
        models.append(
            {
                "model_id": f"AMEX-{u['code']}",
                "unit": u["code"],
                "problem": u["name"],
                "phase": u["phase"],
                "method": u["method"],
                "category": u["category"],
                "recommended_for_production": u["recommended"],
                "verdict": u["verdict"],
                "criteria": f"{u['criteria_met']} of {u['criteria_total']} {F.CRITERIA_LABEL} met",
                "service": {"name": s.get("name"), "port": s.get("port"), "dir": s.get("dir")},
                "fingerprinted_artifacts": artifacts_of(u["folder"]),
                "model_card": f"{u['folder']}/MODEL_CARD.md",
                "report_pack": f"{u['folder']}/reports/README.md",
                "open_findings": len(u["findings"]) + sum(c["status"] == "Fail" for c in u["criteria"]),
            }
        )
    return {
        "platform": "AMEX RiskIQ Enterprise Credit Risk Platform",
        "models": models,
        "note": "Built by scripts/build_governance.py from the saved results, policies and SHA-256 sidecars.",
    }


def findings(us: list[dict]) -> list[dict]:
    rows = []
    for u in us:
        k = 1
        for f in u["findings"]:
            rows.append(
                {
                    "finding_id": f"F-{u['code']}-{k:03d}",
                    "model_id": f"AMEX-{u['code']}",
                    "area": "Source conflict in saved results",
                    "severity": "High" if u["n"] == 10 else "Medium",
                    "finding": f,
                    "evidence": "; ".join(sorted(u["sources"])),
                    "status": "Open - laptop re-run",
                }
            )
            k += 1
        for c in u["criteria"]:
            if c["status"] == "Fail":
                rows.append(
                    {
                        "finding_id": f"F-{u['code']}-{k:03d}",
                        "model_id": f"AMEX-{u['code']}",
                        "area": "Documented threshold not met",
                        "severity": "High",
                        "finding": f"{c['criterion']}: threshold {c['threshold']}, observed {c['observed']}",
                        "evidence": c["source"],
                        "status": "Open",
                    }
                )
                k += 1
    gaps = [
        (
            "P01",
            "Champion model not committed (multi-GB); the PD service is degraded until it is mounted.",
            "01_.../models/README.md",
        ),
        ("P02", "Uses the same uncommitted champion model as Problem 1.", "scripts/platform_services.py"),
        (
            "P12",
            "Per-customer profile (~29 MB) not committed; CI uses a two-row SYNTHETIC fixture.",
            "README.md (The 14 services)",
        ),
        (
            "P13",
            "Per-customer profile (~38 MB) not committed; CI uses a two-row SYNTHETIC fixture.",
            "README.md (The 14 services)",
        ),
    ]
    for code, text, ev in gaps:
        rows.append(
            {
                "finding_id": f"F-{code}-G01",
                "model_id": f"AMEX-{code}",
                "area": "Artifact availability",
                "severity": "Low",
                "finding": text,
                "evidence": ev,
                "status": "Accepted - size policy",
            }
        )
    return rows


def evidence(us: list[dict]) -> list[dict]:
    rows = []
    for u in us:
        for kpi in u["kpis"]:
            rows.append(
                {
                    "unit": u["code"],
                    "figure": kpi["label"],
                    "value": kpi["value"],
                    "source_files": "; ".join(sorted(u["sources"])),
                    "shown_in": f"{u['folder']}/reports/* (6 formats); README.md; index.html",
                }
            )
        rows.append(
            {
                "unit": u["code"],
                "figure": "Criteria met",
                "value": f"{u['criteria_met']} of {u['criteria_total']}",
                "source_files": "; ".join(sorted({c["source"] for c in u["criteria"]})) or "-",
                "shown_in": f"{u['folder']}/artifacts/{u['code']}_criteria.csv",
            }
        )
    return rows


def dictionary() -> list[dict]:
    bundle_path = "04_Problem4_Delinquency_Escalation_Loss_Severity/src/severity_scoring_bundle.json"
    b = F.j(bundle_path)
    used: dict[str, set] = {}
    for n, path in (
        (6, "06_Problem6_Dynamic_Behavioral_Credit_Scoring/docs/dynamic_behavioral_scoring_policy.json"),
        (8, "08_Problem8_Roll_Rate_Modeling/docs/roll_rate_policy.json"),
        (11, "11_Problem11_Real_Time_Portfolio_Monitoring/docs/portfolio_monitoring_policy.json"),
    ):
        d = F.j(path)
        cols = (
            d.get("feature_space", {}).get("features")
            or d.get("monitored_features", {}).get("features")
            or d.get("monitored_base_columns", {}).get("columns")
            or []
        )
        for c in cols:
            used.setdefault(c, set()).add(f"P{n:02d}")
            used.setdefault(re.sub(r"_(last|trend_delta|trend_slope)$", "", c), set()).add(f"P{n:02d}")
    rows: list[dict] = [
        {
            "column": "customer_ID",
            "group": "key",
            "base_column": "customer_ID",
            "dtype": "string (64 hex characters)",
            "description": "Anonymised customer identifier",
            "source": KAGGLE,
        },
        {
            "column": "S_2",
            "group": "key",
            "base_column": "S_2",
            "dtype": "date",
            "description": "Statement date (one row per monthly statement)",
            "source": KAGGLE,
        },
        {
            "column": "target",
            "group": "label",
            "base_column": "target",
            "dtype": "int {0,1}",
            "description": "1 = customer defaults within 120 days after the latest statement (train_labels.csv)",
            "source": KAGGLE,
        },
    ]
    for f in b["features"]:
        mean, std = b["means"][f], b["stds"][f]
        m = re.match(r"([A-Z])_(\d+)_(last|trend_delta|trend_slope)$", f)
        base = f"{m.group(1)}_{m.group(2)}" if m else f
        rows.append(
            {
                "column": f,
                "group": PREFIX.get(f[0], "other"),
                "base_column": base,
                "dtype": "float",
                "description": (
                    f"{PREFIX.get(f[0], 'feature')} {base} (masked by Kaggle): "
                    f"{TRANSFORM.get(m.group(3), '') if m else ''}"
                ),
                "train_mean": round(float(mean), 6),
                "train_std": round(float(std), 6),
                "used_by": ";".join(sorted({"P04"} | used.get(f, set()) | used.get(base, set()))),
                "source": bundle_path,
            }
        )
    return rows


def provenance() -> list[dict]:
    files = ["train_data.csv", "train_labels.csv", "test_data.csv", "sample_submission.csv"]
    return [
        {
            "dataset": "Kaggle American Express Default Prediction",
            "file": f,
            "source_url": KAGGLE,
            "bytes": "pending laptop run",
            "sha256": "pending laptop run",
            "status": "not redistributed; fill with: sha256sum <file> on the machine holding the data",
        }
        for f in files
    ]


def policies() -> list[dict]:
    rows = []
    for p in sorted(ROOT.glob("[01][0-9]_Problem*/src/*policy*.json")) + sorted(
        ROOT.glob("[01][0-9]_Problem*/docs/*policy*.json")
    ):
        d = json.loads(p.read_text(encoding="utf-8"))
        side = p.with_name(p.name + ".sha256")
        rows.append(
            {
                "policy": F.rel(p),
                "version_utc": d.get("generated_at_utc", ""),
                "sha256": sha(p),
                "fingerprint_sidecar": (
                    ("matches" if side.read_text().split()[0] == sha(p) else "MISMATCH") if side.exists() else "none"
                ),
                "change": "current version (written by the policy notebook)",
            }
        )
    rows += [
        {
            "policy": "07_Problem7_Early_Warning_System/src/early_warning_deployment_policy.json",
            "version_utc": "",
            "sha256": "",
            "fingerprint_sidecar": "",
            "change": "v1 run (candidate 8, lift below the 1.5x target, not recommended) superseded by the validated "
            "candidate-10 run; see 07_.../CHANGELOG.md and README historical record",
        },
        {
            "policy": "10_Problem10_Credit_Line_Management/docs/credit_line_policy.json",
            "version_utc": "",
            "sha256": "",
            "fingerprint_sidecar": "",
            "change": "2026-08-27 PD_TREND redesigned (Notebooks 54-55); Notebooks 56-57 not re-run, so the committed "
            "deployment policy reflects the pre-redesign run; see 10_.../CHANGELOG.md",
        },
    ]
    return rows


def corrections() -> list[dict]:
    rows = [
        (
            "1.0.1 (PR #26)",
            "07_.../README.md, MODEL_CARD.md",
            "Problem 7 operating point",
            "candidate 8, 1.41x lift, NOT recommended, $4,224,135",
            "candidate 10, 1.67x, recommended, $2,912,145",
            "described the superseded v1 run; saved deployment policy is the validated run",
        ),
        (
            "1.0.1 (PR #26)",
            "10_.../MODEL_CARD.md",
            "Problem 10 status and platform total",
            "NOT recommended; 9-problem total",
            "recommended; 10-problem total (Problem 14 aggregation)",
            "aligned with Problem 14's aggregation; see finding F-P10-001 for the conflicting committed policy",
        ),
        (
            "1.0.1 (PR #26)",
            "14_.../MODEL_CARD.md; 00_Executive_Rollup_Report/README.md",
            "Platform net value per cycle",
            "$429,926,252.73",
            "$432,132,848.85 ($432.13M)",
            "stale total; saved aggregation value",
        ),
        (
            "1.0.1 (PR #26)",
            "README.md; index.html",
            "Problem 1 quality metric",
            "0.9615 shown as Problem 1's own AUC",
            "0.9620 (Notebook 05 registry) with the 0.9615 re-score noted",
            "Problem 1's own registry is the source of truth",
        ),
        (
            "1.0.1 (PR #26)",
            "14_.../notebooks (Notebook 70 registry text)",
            "Problem 7 note",
            "NOT recommended / EXCLUDED",
            "recommended, included",
            "stale note; four roll-up reports PENDING a laptop re-run",
        ),
        (
            "1.0.0 (PR #24)",
            "README.md; index.html",
            "headline counts and statuses",
            "hand-typed figures",
            "generated from the saved results by scripts/build_site.py",
            "accuracy rule: only saved results",
        ),
    ]
    return [dict(zip(["release", "file", "figure", "old", "new", "why"], r)) for r in rows]


def environment() -> list[dict]:
    rows = []
    for p in sorted(ROOT.glob("requirements*.txt")) + sorted(ROOT.glob("[01][0-9]_Problem*/**/requirements*.txt")):
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*([A-Za-z0-9_.\-\[\]]+)\s*==\s*([^\s;#]+)", line)
            if m:
                rows.append({"file": F.rel(p), "package": m.group(1), "version": m.group(2)})
    return rows


def configs(us: list[dict]) -> dict[str, dict]:
    p5 = F.j("05_Problem5_Early_Payment_Default_Detection/docs/early_default_policy.json")
    p8 = F.j("08_Problem8_Roll_Rate_Modeling/reports/modeling/roll_rate_modeling_results.json")
    stats = p5["statement_count_stats"]
    pipeline = {
        "platform": "AMEX RiskIQ Enterprise Credit Risk Platform",
        "project_root_env": "AMEX_PROJECT_ROOT",
        "random_seed": p5["random_seed"],
        "split": {
            "train_customers": p8["n_train_customers"],
            "holdout_customers": p8["n_holdout_customers"],
            "source": "08_.../reports/modeling/roll_rate_modeling_results.json (same split as Problem 1)",
        },
        "run_order": (
            "1 -> 2 -> 4 -> 3 -> 5 -> 6, 7 -> 8 -> 9 -> 10 -> 11 -> 12 -> 13 -> 14 "
            "(orchestration/pipeline_flow.py --plan)"
        ),
        "units": [
            {"unit": u["code"], "folder": u["folder"], "policy": f"{u['folder']}/config/{u['code']}_policy.json"}
            for u in us
        ],
        "reporting": {
            "feeds": "src/reporting/amex_feeds.py",
            "renderer": "src/reporting/exec_report.py",
            "build": "scripts/build_exec_reports.py",
        },
        "runtime": {
            "module": "src/runtime/nb_runtime.py",
            "cpu_ram_cap": 0.92,
            "thermal_hold_seconds": 20,
            "hold_every_minutes": 10,
            "hold_gate_celsius": 50,
        },
    }
    contract = {
        "dataset": "Kaggle American Express Default Prediction",
        "source": KAGGLE,
        "grain": "one row per customer per monthly statement",
        "columns": [
            {"name": "customer_ID", "type": "string", "pattern": "^[0-9a-f]{64}$", "nullable": False},
            {"name": "S_2", "type": "date", "nullable": False},
            {"name": "target", "type": "int", "allowed": [0, 1], "file": "train_labels.csv", "nullable": False},
            {
                "name": "D_*, S_*, P_*, B_*, R_*",
                "type": "float",
                "nullable": True,
                "note": "masked, normalised by Kaggle",
            },
        ],
        "statements_per_customer": {
            "min": stats["min"],
            "max": stats["max"],
            "median": stats["median"],
            "customers": stats["n_customers"],
            "source": "05_.../docs/early_default_policy.json",
        },
        "engineered_features": {
            "count": len(
                F.j("04_Problem4_Delinquency_Escalation_Loss_Severity/src/severity_scoring_bundle.json")["features"]
            ),
            "dictionary": "governance/data_dictionary.csv",
        },
    }
    dq = {
        "rules": [
            {"id": "DQ01", "rule": "customer_ID matches ^[0-9a-f]{64}$", "source": "data_contract.json"},
            {"id": "DQ02", "rule": "target in {0, 1}, one label row per customer", "source": "Kaggle data description"},
            {
                "id": "DQ03",
                "rule": f"statements per customer between {stats['min']} and {stats['max']}",
                "source": "05_.../docs/early_default_policy.json",
            },
            {"id": "DQ04", "rule": "S_2 parses as a date", "source": "data_contract.json"},
            {
                "id": "DQ05",
                "rule": "every scored customer of Problems 12 and 13 is in the same eligible population",
                "source": "14_.../executive_dashboard_data.json population_consistency_passed",
            },
        ],
        "results": (
            "pending laptop run - the raw data is not in the repository; Problem 1 Notebook 03 runs the " "validation"
        ),
    }
    return {"pipeline_config.json": pipeline, "data_contract.json": contract, "dq_rules.json": dq}


def plan() -> dict[Path, str]:
    us = F.units()
    out = {
        GOV / "model_inventory.json": _json(inventory(us)),
        GOV
        / "model_findings.csv": _csv(
            findings(us), ["finding_id", "model_id", "area", "severity", "finding", "evidence", "status"]
        ),
        GOV / "evidence_ledger.csv": _csv(evidence(us), ["unit", "figure", "value", "source_files", "shown_in"]),
        GOV
        / "data_dictionary.csv": _csv(
            dictionary(),
            ["column", "group", "base_column", "dtype", "description", "train_mean", "train_std", "used_by", "source"],
        ),
        GOV
        / "data_provenance_log.csv": _csv(provenance(), ["dataset", "file", "source_url", "bytes", "sha256", "status"]),
        GOV
        / "policy_change_log.csv": _csv(
            policies(), ["policy", "version_utc", "sha256", "fingerprint_sidecar", "change"]
        ),
        GOV / "correction_register.csv": _csv(corrections(), ["release", "file", "figure", "old", "new", "why"]),
        GOV / "environment_packages.csv": _csv(environment(), ["file", "package", "version"]),
    }
    for name, obj in configs(us).items():
        out[CFG / name] = _json(obj)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    files = plan()
    stale = [str(k.relative_to(ROOT)) for k, v in files.items() if not k.exists() or k.read_text(encoding="utf-8") != v]
    if a.check:
        if stale:
            print("out of date: " + ", ".join(stale) + "\nrun: python scripts/build_governance.py")
            return 1
        print(f"governance pack and config current ({len(files)} files)")
        return 0
    for k, v in files.items():
        k.parent.mkdir(parents=True, exist_ok=True)
        k.write_text(v, encoding="utf-8")
    print(f"wrote {len(files)} files ({len(stale)} changed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
