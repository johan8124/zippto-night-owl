# Zippto Night Owl — submission guide

## What is ready

- Source-aware cleaning pipeline and M1 data-quality audit.
- M2 economics by hour band and city, with full margin build-up and store-night break-even density.
- M4 customer-level experiment readout, randomization checks, confidence intervals, significance tests, baseline-adjusted sensitivity and weekly novelty trend.
- Bonus daytime-order analysis and exploratory 4-week demand forecast.
- Streamlit dashboard source with the required filters, headline KPIs, charts and order-level drill-down.
- Final one-page CFO memo, AI-judgment log, and a final PDF / editable DOCX report containing all 12 official question answers.

## M3 status

All 12 official prompts are now recorded in `reports/12_business_questions.md`. Full DuckDB queries are in `sql/12_business_questions.sql`; the answer table includes the result and core query expression for every question. The PDF and DOCX report include the answers and query summaries.

## Update the existing public repository

The public repository is `johan8124/zippto-night-owl`. Extract the final update package over the existing local repository folder, allowing updated files to replace older versions. Open PowerShell in that existing repository folder.

1. Review the changed files:

```powershell
git status --short
```

2. Stage, commit and push the corrected analysis, dashboard, SQL and report:

```powershell
git add .
git commit -m "fix: finalize refund-linked economics and M3 answers"
git push
```

Make only genuine commits; do not fabricate commit dates or split meaningless changes to imitate a five-day history.

The raw source ZIP is excluded from Git by `.gitignore`. Download the official release and place it at `data/raw/zippto_night_owl_v1.zip` only when reproducing the pipeline locally.

## Run locally

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python src/run_analysis.py --zip data/raw/zippto_night_owl_v1.zip
python src/forecast_night_demand.py
pytest -q
streamlit run dashboard/app.py
```

The dashboard reads the smaller `data/processed/dashboard_orders_8w.csv.gz` launch-window extract, which includes `analysis_*` fields that attribute refund rows to parent-order dimensions. The full `data/processed/clean_orders.csv.gz` remains in the repository for 16-week SQL analysis. Keep both files and `dashboard/app.py` in the same commit.

## Publish the live dashboard

1. Sign in to Streamlit Community Cloud with GitHub.
2. Choose the `zippto-night-owl` repository, `main` branch and `dashboard/app.py` as the app entry point.
3. Deploy and wait for the platform to finish its build.
4. Open the resulting URL in a private/incognito browser window. Test all four filters, the Night Owl toggle, status drill-down and CSV export. The site must open without login.
5. Keep the live link available through the competition's required retention period.

## Publish the report

The report PDF is `reports/Zippto_Night_Owl_Analysis_Report.pdf`; the editable source is `reports/Zippto_Night_Owl_Analysis_Report.docx`. Once the public GitHub repository is live, use the public PDF URL from that repository as the report link, or upload the PDF to Google Drive with viewer access for anyone with the link. Recheck it in an incognito window.

## Three-line submission description (draft)

1. Cleaned and reconciled 340,249 raw order rows, documenting duplicate resolution, city normalization, source-aware UTC-to-IST handling, refund reversals and test-order exclusion.
2. Built city/hour contribution economics and evaluated the customer-randomized free-delivery experiment using randomization checks, confidence intervals, significance tests, baseline-adjusted sensitivity and an eight-week novelty trend.
3. Delivered a Streamlit dashboard with business filters and order-level drill-down, plus a CFO decision memo, four-week demand forecast and transparent AI-use / validation log.

## Walkthrough preparation

Be ready to explain, without reading from the report:

- Why `app` timestamps are interpreted as IST while `legacy_pos` timestamps are parsed from UTC and converted to IST.
- Why duplicate order IDs are reconciled before deduplication and why the `app` copy wins only when cross-source duplicates agree on business attributes.
- Why refunds reverse net revenue but do not count as new delivered orders or incur another rider/packaging charge.
- How the 22% gross margin, discounts, delivery fee, rider cost, packaging and allocated store-night cost build contribution margin.
- Why randomized customer assignment means zero-order users remain in the experiment denominator.
- Why free delivery can increase order frequency without significantly improving conversion/AOV, while reducing contribution.
- The first generic timestamp parser's UTC assumption was wrong and how the source-aware rule was validated.

## Final validation notes

The local project includes the complete M1-M7 analysis and M3 answer set. After pushing, verify that Streamlit has redeployed the updated dashboard and that its Night Owl CM is -₹714,893.05 (-₹24.36/order). Verify the public PDF link in an incognito window. The SQL is written for DuckDB. With the project virtual environment and requirements installed, run `python src/run_m3_queries.py` from the repository root to create the views and print Q01-Q12 results in one session. Compare those outputs with `reports/12_business_questions.md` before the walkthrough.
