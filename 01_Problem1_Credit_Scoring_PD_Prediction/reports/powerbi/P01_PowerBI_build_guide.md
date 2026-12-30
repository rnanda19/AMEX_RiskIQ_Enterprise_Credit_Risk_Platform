# Problem 1: Credit Scoring (Static PD) - Power BI build guide

`P01_Power_BI_Dashboard.pbix` is an EMPTY PLACEHOLDER. Open Power BI Desktop, load the CSV files in `data/` (one table each; `*_kpis.csv` for the cards, `*_criteria.csv` for the scorecard), build an Overview page (KPI cards + criteria bar chart), a Criteria page (table with conditional formatting on status) and one page per results table, then save over the placeholder.

Same truth: the CSVs come from the same feed as the Word, Excel, PowerPoint, PDF and HTML reports (content sha256 `6f11cee94349485b8a5a54a79fd51e9e4624b4395aee8d6a52e41fd0d1f2da65`).

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > Data: Kaggle American Express Default Prediction (public, anonymised monthly card statements) - figures read from this problem's saved notebook results; dollar values are internal management estimates.
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > Kaggle American Express Default Prediction competition data: anonymised monthly card statements (customer_ID, statement date and 188 masked D_/S_/P_/B_/R_ features) with a default label. Every figure in this report is read from the saved notebook results listed below; no raw data is read and no model is re-run.
3. **Data page** - load `P01_data_source.csv` (table visual: item, detail) and `P01_sector_coverage.csv` (table + bar chart of company-years by sector).
