# 0008 - One feed per problem renders every report format

- Status: accepted · Date: 2026-12-30
- Adopted from Corporate Credit Risk IQ ADR 0002.

## Context
Each problem's notebooks wrote their own Word, Excel, HTML and PDF reports at different times, so the same KPI
could read differently in different formats (see `reports/consistency_report.md`).

## Decision
`src/reporting/amex_feeds.py` builds one feed per problem and one for the roll-up from the saved results only;
`src/reporting/exec_report.py` (vendored from Corporate Credit Risk IQ) renders it into Word, Excel (tables + native
charts), PowerPoint, PDF, an offline interactive HTML report (ECharts, filters, light/dark) and a Power BI pack
(placeholder .pbix + CSV tables + build guide). Every format prints the feed's SHA-256 content hash
("same truth"). `scripts/build_exec_reports.py --check` and `tests/test_exec_reports.py` fail when a format is
missing or carries another hash, and the roll-up records are copied from the unit records, never recomputed.

## Consequences
A KPI changes in all six formats at once or not at all. The notebooks' own reports stay where they are (historical
outputs, still checked by the consistency report).
