"""Orchestrate the AMEX RiskIQ pipeline with Prefect: the 73 notebooks of the 14 problems, in dependency order.

Each notebook runs as a Prefect task (logs, run history, timings). Problems build on each other (1 -> 2 -> 3/4 ...
-> 14's executive aggregation), and the notebook numbers 01-73 already encode that order. Notebooks run one at a
time on purpose - each already uses the machine's cores up to its own WARP cap. Executed copies go to
orchestration/runs/<timestamp>/; the notebooks in the repository are never modified.

    pip install -r requirements-ops.txt
    python orchestration/pipeline_flow.py --plan                # show the order, run nothing
    python orchestration/pipeline_flow.py --problem 9           # one problem's notebooks (50-53)
    python orchestration/pipeline_flow.py --from 70             # rebuild only the executive layer (70-73)
    python orchestration/pipeline_flow.py --serve-monitoring    # monitoring notebooks (12, 23) on the 1st of each month
    prefect server start  (optional)                            # dashboard of runs at http://127.0.0.1:4200

Set AMEX_PROJECT_ROOT to your local platform folder (with the Kaggle data and the large artifacts) first.
"""

from __future__ import annotations

import argparse
import datetime
import os
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PREFECT_SERVER_ANALYTICS_ENABLED", "false")  # no usage data leaves the institution
MONITORING = ("12", "23")  # Problem 1 PD monitoring and Problem 2 risk-tier monitoring (PSI / drift)
MONITORING_CRON = "0 7 1 * *"  # 07:00 on the 1st of every month (machine's local time)


def plan() -> list[tuple[str, Path, int]]:
    """(notebook number, path, problem number) for every notebook, ordered by notebook number."""
    steps = []
    for nb in ROOT.glob("[01][0-9]_Problem*/notebooks/*.ipynb"):
        m = re.match(r"(\d{2})_", nb.name)
        if m:
            steps.append((m.group(1), nb, int(nb.parts[-3][:2])))
    return sorted(steps)


def select(steps, start: str | None = None, problem: int | None = None, only: tuple[str, ...] = ()):
    if problem is not None:
        steps = [s for s in steps if s[2] == problem]
    if only:
        steps = [s for s in steps if s[0] in only]
    if start:
        ids = [s[0] for s in steps]
        if start not in ids:
            raise SystemExit(f"--from {start}: not a notebook number")
        steps = steps[ids.index(start) :]
    if not steps:
        raise SystemExit("nothing to run")
    return steps


def run_notebook(nb_path: str, out_dir: str, kernel: str, timeout_s: int) -> dict:
    """Execute one notebook with its own folder as the working directory; save the executed copy."""
    import nbformat
    from nbclient import NotebookClient

    p = Path(nb_path)
    nb = nbformat.read(p, as_version=4)
    t0 = time.perf_counter()
    client = NotebookClient(nb, timeout=timeout_s, kernel_name=kernel, resources={"metadata": {"path": str(p.parent)}})
    try:
        client.execute()
    finally:
        out = Path(out_dir) / p.name
        out.parent.mkdir(parents=True, exist_ok=True)
        nbformat.write(nb, out)
    return {"notebook": p.name, "seconds": round(time.perf_counter() - t0, 1), "executed_copy": str(out)}


def as_params(steps) -> list[list]:
    return [[sid, str(nb), prob] for sid, nb, prob in steps]


def build_flow():
    from prefect import flow, get_run_logger, task

    nb_task = task(run_notebook, name="run-notebook", retries=0, log_prints=True)

    @flow(name="amex-riskiq-pipeline", log_prints=True)
    def pipeline(steps: list, kernel: str = "python3", timeout_s: int = 14400) -> list:
        log = get_run_logger()
        run_dir = ROOT / "orchestration" / "runs" / datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        results = []
        for sid, nb, prob in steps:
            log.info(f"notebook {sid} (problem {prob}) -> {Path(nb).name}")
            results.append(nb_task.with_options(name=f"nb{sid}")(str(nb), str(run_dir), kernel, timeout_s))
        log.info(f"{len(results)} notebooks run; executed copies in {run_dir}")
        return results

    return pipeline


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true", help="print the run order and exit")
    ap.add_argument("--from", dest="start", help="notebook number to resume from, e.g. 70")
    ap.add_argument("--problem", type=int, help="only this problem's notebooks (1-14)")
    ap.add_argument("--kernel", default=os.environ.get("AMEX_KERNEL", "python3"))
    ap.add_argument("--timeout", type=int, default=14400, help="seconds per notebook")
    ap.add_argument("--serve-monitoring", action="store_true", help="schedule the monitoring notebooks (12, 23)")
    ap.add_argument("--cron", default=MONITORING_CRON, help=f"schedule for --serve-monitoring ({MONITORING_CRON})")
    args = ap.parse_args()
    steps = select(plan(), args.start, args.problem)
    if args.plan:
        for i, (sid, nb, prob) in enumerate(steps, 1):
            print(f"{i:2d}. nb {sid}  problem {prob:>2}  {nb.relative_to(ROOT)}")
        return
    if args.serve_monitoring:
        build_flow().serve(
            name="amex-riskiq-monthly-monitoring",
            cron=args.cron,
            parameters={"steps": as_params(select(plan(), only=MONITORING)), "kernel": args.kernel},
            tags=["amex-riskiq", "monitoring"],
        )
        return
    build_flow()(as_params(steps), kernel=args.kernel, timeout_s=args.timeout)


if __name__ == "__main__":
    main()
