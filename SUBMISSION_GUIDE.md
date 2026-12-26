# Zippto Night Owl — submission guide

## What is ready

- Source-aware cleaning pipeline and M1 data-quality audit.
- M2 economics by hour band and city, with full margin build-up and store-night break-even density.
- M4 customer-level experiment readout, randomization checks, confidence intervals, significance tests, baseline-adjusted sensitivity and weekly novelty trend.
- Bonus daytime-order analysis and exploratory 4-week demand forecast.
- Streamlit dashboard source with the required filters, headline KPIs, charts and order-level drill-down.
- Preliminary CFO memo, AI-judgment log, and an 8-page PDF / editable DOCX analysis report.

## Before submission: mandatory missing item

The exact 12 business-question prompts were not present in the supplied brief text or dataset ZIP. Do not submit the M3 section as complete until the official prompts are copied into `reports/12_business_questions.md`, answered with one saved query each, and reconciled to the report/dashboard. The current template deliberately leaves these unanswered rather than inventing them.

## Create the required public repository

1. Create a new **public** repository named `zippto-night-owl` under your own GitHub account. Do not initialize it with a second README, licence or `.gitignore`.
2. Extract this project bundle locally and open PowerShell in the extracted folder.
3. Create the repository and push the first snapshot:

```powershell
git init
git branch -M main
git add .
git commit -m "chore: initialize Zippto Night Owl Round 2 analysis"
git remote add origin https://github.com/<your-username>/zippto-night-owl.git
git push -u origin main
```

4. Continue making genuine, meaningful commits as the 12-question analysis and publishing checks are completed. Do not fabricate commit dates or split meaningless changes just to create a commit pattern.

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

The committed `data/processed/clean_orders.csv.gz` lets the dashboard load without rerunning the raw-data pipeline. Re-run the pipeline when validating or changing the analysis.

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

## Status of the submission

This is a strong preliminary build, not a final submission. M3 is blocked by the missing official question wording. The Streamlit app source is syntax-checked, but it has not been launched or verified on Streamlit Community Cloud in this environment. The public repository, public dashboard URL and public report URL must be created and tested by the account owner.
