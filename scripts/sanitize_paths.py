"""Remove the author's local machine paths from notebooks, saved results and docs (path sanitising only).

    python scripts/sanitize_paths.py           # rewrite in place (text substitution; notebook outputs untouched
                                               # except the path strings themselves)
    python scripts/sanitize_paths.py --check   # CI: fail if a local path or username is still present

Notebook path constants become an environment override with auto-detection:
    PROJECT_ROOT = AMEX_PROJECT_ROOT, else the nearest folder above the working directory holding
    artifacts/project_config.json, else the working directory.
Recorded paths inside saved JSON results and notebook outputs become <AMEX_PROJECT_ROOT> / <AMEX_DATA_ROOT>.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT = {".ipynb", ".json", ".md", ".py", ".csv", ".txt", ".yml", ".yaml", ".html", ".cff", ".toml"}

OLD_CODE = (
    'PROJECT_ROOT = Path(r\\"C:\\\\Users\\\\rnand\\\\Downloads\\\\amex-default-prediction'
    '\\\\AMEX_Enterprise_Credit_Risk_Platform\\")'
)
NEW_CODE = (
    'PROJECT_ROOT = Path(__import__(\\"os\\").environ.get(\\"AMEX_PROJECT_ROOT\\") or next((p for p in '
    '(Path.cwd(), *Path.cwd().parents) if (p / \\"artifacts\\" / \\"project_config.json\\").exists()), '
    "Path.cwd()))  # env override, else auto-detect"
)
SEP = r"(\\\\|\\|/)"
RULES = [
    (
        re.compile(
            r"C:" + SEP + r"Users\1rnand\1Downloads\1amex-default-prediction\1AMEX_Enterprise_Credit_Risk_Platform"
        ),
        "<AMEX_PROJECT_ROOT>",
    ),
    (
        re.compile(r"C:" + SEP + r"Users\1rnand\1Downloads\1amex-default-prediction\1Raw Data From Kaggle"),
        "<AMEX_DATA_ROOT>",
    ),
    (re.compile(r"C:" + SEP + r"Users\1rnand\1"), r"C:\1Users\1<user>\1"),
    (re.compile(r"C:" + SEP + r"Users\1rnand\b"), r"C:\1Users\1<user>"),
]
LEFTOVER = re.compile(r"C:(\\+|/)Users(\\+|/)rnand|/Users/rnand|OneDrive - |rnand\\\\|\\\\rnand")
SKIP = {"scripts/sanitize_paths.py"}


def tracked() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True)
    return [ROOT / p for p in out.stdout.splitlines() if Path(p).suffix in TEXT and p not in SKIP]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    dirty = []
    for f in tracked():
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8", errors="surrogateescape")
        if args.check:
            if LEFTOVER.search(text):
                dirty.append(f)
            continue
        new = text.replace(OLD_CODE, NEW_CODE)
        for rx, rep in RULES:
            new = rx.sub(rep, new)
        if new != text:
            f.write_text(new, encoding="utf-8", errors="surrogateescape")
            print(f"sanitised {f.relative_to(ROOT)}")
    for f in dirty:
        print(f"local path or username left in {f.relative_to(ROOT)}")
    return 1 if dirty else 0


if __name__ == "__main__":
    raise SystemExit(main())
