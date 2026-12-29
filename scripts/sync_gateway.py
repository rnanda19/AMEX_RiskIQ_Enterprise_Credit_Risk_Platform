"""Copy shared/riskiq_gateway.py next to every service module (each service keeps a self-contained Docker build
context). ``--check`` fails if any vendored copy differs from the single source - run by CI and a test."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from platform_services import SERVICES  # noqa: E402

SOURCE = ROOT / "shared" / "riskiq_gateway.py"


def targets() -> list[Path]:
    return [ROOT / s["module_dir"] / "riskiq_gateway.py" for s in SERVICES]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="fail instead of writing when a copy is out of date")
    args = ap.parse_args()
    src = SOURCE.read_bytes()
    stale = [t for t in targets() if not t.exists() or t.read_bytes() != src]
    if args.check:
        for t in stale:
            print(f"out of date: {t.relative_to(ROOT)} (run: python scripts/sync_gateway.py)")
        return 1 if stale else 0
    for t in stale:
        t.write_bytes(src)
        print(f"updated {t.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
