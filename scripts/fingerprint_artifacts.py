"""Write or check the SHA-256 fingerprints (``<file>.sha256``) that the services verify before loading an artifact.

    python scripts/fingerprint_artifacts.py            # (re)write sidecars for every committed service artifact
    python scripts/fingerprint_artifacts.py --check    # CI: fail if a sidecar is missing or does not match
    python scripts/fingerprint_artifacts.py --root /mnt/amex-project   # fingerprint the real Problem 1/2 models
                                                                      # (every *.joblib under that folder)

Re-fingerprint ONLY after you have reviewed a new artifact: the fingerprint is what makes the service trust it.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from platform_services import SERVICES  # noqa: E402

# Other committed copies of the same artifacts that the tests or notebooks load directly.
EXTRA = [
    "03_Problem3_Expected_Credit_Loss_IFRS9_CECL/reports/validation_deployment/ecl_scoring_bundle.json",
    "04_Problem4_Delinquency_Escalation_Loss_Severity/reports/validation_deployment/severity_scoring_bundle.json",
    "09_Problem9_Collections_Optimization/models/collections_propensity_xgboost.joblib",
]


def committed() -> list[Path]:
    files = [ROOT / s["context"] / a for s in SERVICES for a in s["artifacts"]]
    files += [ROOT / e for e in EXTRA]
    return sorted(set(files))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--root", type=Path, help="fingerprint every *.joblib under this folder instead")
    args = ap.parse_args()
    files = sorted(args.root.rglob("*.joblib")) if args.root else committed()
    bad = 0
    for f in files:
        side = Path(str(f) + ".sha256")
        line = f"{digest(f)}  {f.name}\n"
        if args.check:
            if not side.exists() or side.read_text(encoding="utf-8").split()[0] != line.split()[0]:
                print(f"missing or stale fingerprint: {side.relative_to(ROOT) if not args.root else side}")
                bad += 1
        elif not side.exists() or side.read_text(encoding="utf-8") != line:
            side.write_text(line, encoding="utf-8")
            print(f"wrote {side.relative_to(ROOT) if not args.root else side}")
    if args.check:
        print(f"{len(files) - bad}/{len(files)} artifact fingerprints verified")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
