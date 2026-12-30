"""Build the executive report pack of every problem and of the roll-up from ONE feed each (Corporate ADR 0002).

For each problem ("unit") this reads only the unit's saved results (src/reporting/amex_feeds.py) and writes:

    <unit>/config/<code>_policy.json                 documented thresholds (copied from the policy notebooks' JSON)
    <unit>/artifacts/<code>_report_feed.json         the feed's content + its same-truth sha256
    <unit>/artifacts/<code>_criteria.csv             criteria scorecard (threshold, observed, pass/fail, source)
    <unit>/reports/{word,excel,powerpoint,pdf,html,powerbi,charts}/   the six formats + charts
    <unit>/reports/README.md                         links to every format, live on GitHub Pages

and for the roll-up 00_Executive_Rollup_Report/artifacts/<code>_rollup.json, rollup_summary.json and the roll-up pack
in 00_Executive_Rollup_Report/reports/. Roll-up figures are copied from the unit records, never recomputed.

    python scripts/build_exec_reports.py           # write everything (charts rendered once, then reused)
    python scripts/build_exec_reports.py --check   # CI: JSON/CSV/README current; every format carries the hash
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "reporting"))
sys.path.insert(0, str(ROOT / "scripts"))

import amex_feeds as F  # noqa: E402

TEMPLATE = "amex_unit_report.html"


def _json(obj) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, default=str) + "\n"


def policy(u: dict) -> dict:
    return {
        "unit": u["code"],
        "problem": u["name"],
        "criteria_label": F.CRITERIA_LABEL,
        "note": (
            "Thresholds as documented by the problem's policy notebook (docs/*policy*.json) and its saved statistical-"
            "validation table; not frozen with a hash before modelling. Observed values live in the criteria CSV."
        ),
        "criteria": [{k: c[k] for k in ("id", "criterion", "threshold", "source")} for c in u["criteria"]],
        "no_criteria_note": u.get("no_criteria_note"),
    }


def unit_readme(u: dict, feed: dict) -> str:
    p = F.pack_paths(u["folder"], u["code"])
    live = f"{F.PAGES}/{p['html']}"
    lines = [
        f"# Problem {u['n']} executive report pack",
        "",
        f"**[▶ Open the live interactive report]({live})**  ",
        "GitHub shows HTML files as source code, so open the live report from the link above.",
        "",
        "| Format | File in this repository | On the live site |",
        "|---|---|---|",
    ]
    for label, key, _ in F.FORMATS:
        local = Path(p[key]).relative_to(f"{u['folder']}/reports").as_posix()
        verb = "open" if key in ("html", "pdf") else "download"
        lines.append(f"| {label} | [{local}]({local}) | [{verb}]({F.PAGES}/{p[key]}) |")
    lines += [
        "",
        f"All six formats come from one report feed (`../artifacts/{u['code']}_report_feed.json`) and show the same "
        f"numbers; each carries the content hash `{feed['same_truth_sha256'][:16]}`.",
        "",
        f"**Criteria:** {u['criteria_met']} of {u['criteria_total']} {F.CRITERIA_LABEL} met "
        f"([`../artifacts/{u['code']}_criteria.csv`](../artifacts/{u['code']}_criteria.csv)).",
        "",
        "The Power BI file is a placeholder: open the CSV tables in `powerbi/data/` in Power BI Desktop, build the "
        "pages "
        f"described in `powerbi/{u['code']}_PowerBI_build_guide.md` and save over the `.pbix`.",
        "",
        "Older reports in the topic folders next to these (for example `financial_impact_reporting_packaging/`) are "
        "the "
        "notebooks' own outputs and keep their paths.",
    ]
    return "\n".join(lines) + "\n"


def charts(code: str, specs: list[dict], out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out.mkdir(parents=True, exist_ok=True)
    colours = ["#3b82f6", "#38bdf8", "#1e3a8a"]
    for c in specs:
        fig, ax = plt.subplots(figsize=(8, 4.2), dpi=130)
        n = len(c["series"])
        w = 0.8 / n
        for i, s in enumerate(c["series"]):
            xs = [k + (i - (n - 1) / 2) * w for k in range(len(c["x"]))]
            ax.bar(xs, s["data"], width=w, color=colours[i % 3], label=s["name"])
        ax.set_xticks(
            range(len(c["x"])),
            c["x"],
            rotation=25 if len(c["x"]) > 5 else 0,
            ha="right" if len(c["x"]) > 5 else "center",
        )
        if c.get("log"):
            ax.set_yscale("log")
        ax.set_ylabel(c.get("y", ""))
        ax.set_title(c["title"], loc="left", fontsize=11, color="#1e3a8a")
        ax.spines[["top", "right"]].set_visible(False)
        if n > 1:
            ax.legend(frameon=False)
        fig.text(
            0.01,
            0.01,
            "Source: saved notebook results (see the report's data-source appendix)",
            fontsize=7,
            color="#5f6672",
        )
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        fig.savefig(out / f"{code}_{c['key']}.png")
        plt.close(fig)


def render(feed: dict, p: dict) -> None:
    import exec_report as X

    for k in ("word", "excel", "powerpoint", "pdf", "html"):
        (ROOT / p[k]).parent.mkdir(parents=True, exist_ok=True)
    X.write_word(feed, ROOT / p["word"])
    X.write_excel(feed, ROOT / p["excel"], None, feed.get("excel_charts"))
    X.write_pptx(feed, ROOT / p["powerpoint"])
    X.write_pdf(feed, ROOT / p["pdf"])
    X.write_html(feed, ROOT / p["html"], template=TEMPLATE)
    feed = dict(feed)
    feed["powerbi_guide"] = (
        f"# {feed['title']} - Power BI build guide\n\n"
        f"`{Path(p['powerbi']).name}` is an EMPTY PLACEHOLDER. Open Power BI Desktop, load the CSV files in `data/` "
        "(one table each; `*_kpis.csv` for the cards, `*_criteria.csv` for the scorecard), build an Overview page "
        "(KPI cards + criteria bar chart), a Criteria page (table with conditional formatting on status) and one page "
        "per results table, then save over the placeholder.\n\n"
        f"Same truth: the CSVs come from the same feed as the Word, Excel, PowerPoint, PDF and HTML reports "
        f"(content sha256 `{feed['same_truth_sha256']}`).\n"
    )
    X.write_powerbi(feed, ROOT / p["powerbi_dir"], None, Path(p["powerbi"]).name)


def rollup_charts(summary: dict, recs: list[dict], out: Path) -> None:
    specs: list[dict] = [
        {
            "key": "criteria",
            "title": f"{F.CRITERIA_LABEL.capitalize()} met by problem",
            "x": [r["unit"] for r in recs],
            "series": [
                {"name": "met", "data": [r["criteria_met"] for r in recs]},
                {"name": "not met", "data": [r["criteria_total"] - r["criteria_met"] for r in recs]},
            ],
            "y": "criteria",
        },
        {
            "key": "value",
            "title": "Net value per cycle by problem (USD, log scale)",
            "x": [r["unit"] for r in recs if r["problem_number"] in summary["included_problems"]],
            "series": [
                {
                    "name": "value per cycle",
                    "data": [
                        r["value_per_cycle_usd"] for r in recs if r["problem_number"] in summary["included_problems"]
                    ],
                }
            ],
            "y": "USD",
            "log": True,
        },
    ]
    charts("ROLLUP", specs, out)


def rollup_readme(summary: dict, feed: dict) -> str:
    p = F.pack_paths(F.ROLLUP_DIR, "ROLLUP")
    lines = [
        "# Executive roll-up report pack",
        "",
        f"**[▶ Open the live interactive roll-up]({F.PAGES}/{p['html']})**",
        "",
        "| Format | File in this repository | On the live site |",
        "|---|---|---|",
    ]
    for label, key, _ in F.FORMATS:
        local = Path(p[key]).relative_to(f"{F.ROLLUP_DIR}/reports").as_posix()
        lines.append(
            f"| {label} | [{local}]({local}) | "
            f"[{'open' if key in ('html', 'pdf') else 'download'}]({F.PAGES}/{p[key]}) |"
        )
    lines += [
        "",
        f"{summary['criteria_met']} {F.CRITERIA_LABEL} met; platform net value "
        f"{summary['total_platform_net_value']} per "
        f"cycle. Same-truth hash `{feed['same_truth_sha256'][:16]}`. Per-problem inputs: "
        "`../artifacts/P01_rollup.json` "
        "... `P14_rollup.json`; summary: `../artifacts/rollup_summary.json`.",
    ]
    return "\n".join(lines) + "\n"


def plan() -> tuple[dict[Path, str], list[tuple[dict, dict]], tuple]:
    """Every text file to write, and the feeds to render."""
    us = F.units()
    feeds = [F.unit_feed(u) for u in us]
    files: dict[Path, str] = {}
    renders = []
    for u, f in zip(us, feeds):
        base = ROOT / u["folder"]
        files[base / "config" / f"{u['code']}_policy.json"] = _json(policy(u))
        files[base / "artifacts" / f"{u['code']}_report_feed.json"] = _json(
            {"same_truth_sha256": f["same_truth_sha256"], **f["_truth"]}
        )
        files[base / "artifacts" / f"{u['code']}_criteria.csv"] = F.criteria_frame(u["criteria"]).to_csv(index=False)
        files[base / "reports" / "README.md"] = unit_readme(u, f)
        renders.append((u, f))
    summary, recs = F.rollup(us, feeds)
    rf = F.rollup_feed(summary, recs)
    art = ROOT / F.ROLLUP_DIR / "artifacts"
    for r in recs:
        files[art / f"{r['unit']}_rollup.json"] = _json(r)
    files[art / "rollup_summary.json"] = _json({**summary, "same_truth_sha256": rf["same_truth_sha256"]})
    files[ROOT / F.ROLLUP_DIR / "reports" / "README.md"] = rollup_readme(summary, rf)
    return files, renders, (summary, recs, rf)


def check_binaries(path_hash: list[tuple[Path, str]]) -> list[str]:
    from check_report_consistency import text_of

    bad = []
    for p, h in path_hash:
        if not p.exists():
            bad.append(f"missing: {p.relative_to(ROOT)}")
            continue
        if p.suffix == ".pbix":
            continue
        t = text_of(p) if p.suffix != ".html" else p.read_text(encoding="utf-8")
        flat = "".join(t.split())
        if h[:16] not in flat:
            bad.append(f"stale (hash {h[:16]} not found): {p.relative_to(ROOT)}")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    files, renders, (summary, recs, rf) = plan()
    targets = []
    for u, f in renders:
        p = F.pack_paths(u["folder"], u["code"])
        targets += [
            (ROOT / p[k], f["same_truth_sha256"]) for k in ("html", "pdf", "word", "excel", "powerpoint", "powerbi")
        ]
    p = F.pack_paths(F.ROLLUP_DIR, "ROLLUP")
    targets += [
        (ROOT / p[k], rf["same_truth_sha256"]) for k in ("html", "pdf", "word", "excel", "powerpoint", "powerbi")
    ]
    if a.check:
        stale = [
            str(k.relative_to(ROOT)) for k, v in files.items() if not k.exists() or k.read_text(encoding="utf-8") != v
        ]
        stale += check_binaries(targets)
        if stale:
            print("out of date:\n  " + "\n  ".join(stale) + "\nrun: python scripts/build_exec_reports.py")
            return 1
        print(
            f"report packs current: {len(renders)} units + roll-up, {len(files)} text files, {len(targets)} report "
            "files"
        )
        return 0
    for k, v in files.items():
        k.parent.mkdir(parents=True, exist_ok=True)
        k.write_text(v, encoding="utf-8")
    for u, f in renders:
        pp = F.pack_paths(u["folder"], u["code"])
        charts(u["code"], u["charts"], ROOT / pp["charts"])
        render(f, pp)
        print(f"{u['code']}: {u['criteria_met']} of {u['criteria_total']} criteria, hash {f['same_truth_sha256'][:16]}")
    rollup_charts(summary, recs, ROOT / p["charts"])
    render(rf, p)
    print(f"ROLLUP: {summary['criteria_met']} {F.CRITERIA_LABEL}, hash {rf['same_truth_sha256'][:16]}")
    bad = check_binaries(targets)
    for b in bad:
        print(b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
