# 0003 - README, website and reports read only the saved results

- Status: accepted · Date: 2026-12-29

## Context
Hand-typed headline figures in the README went stale (notebook counts, test counts, a "not recommended" status that
had since been re-verified).

## Decision
`scripts/build_site.py` reads Problem 14's aggregation and each problem's saved JSON and writes the website and the
README block between markers; `--check` runs in CI and a test. Projections are labelled ASSUMPTION; money is shown in
B/M/K shorthand with the exact value next to the headline.

## Consequences
A number can only change by re-running the notebook that owns it.
