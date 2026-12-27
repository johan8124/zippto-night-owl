# Zippto Night Owl 🦉

**India AI Open · Data Analyst (Gen AI) · Round 2 Build**

> Are midnight-to-4 AM grocery orders profitable, and does free delivery create enough incremental customer value to justify its cost?

## Current decision signal

The supplied data currently supports a **do not scale unchanged** recommendation:

- 29,343 delivered Night Owl orders over 56 complete days.
- Night contribution margin after store-night fixed costs: **-₹714,893**, or **-₹24.36 per delivered order**.
- Free delivery increases delivered night orders by **0.0966 per assigned customer** (95% CI 0.0670 to 0.1262; p < 0.001) and all-hour orders by **0.1292** (95% CI 0.0635 to 0.1949; p < 0.001), but it does not significantly improve night or all-order conversion.
- AOV is unchanged (night +₹0.99, p = 0.696; all-order +₹0.44, p = 0.753). The causal variable-contribution impact is **-₹12.73 per assigned customer** before fixed store costs. The **-₹19.43 fully allocated CM/user difference** is an allocation view that assigns shared store-night costs across orders; it is not an incremental fixed-cost effect because total store-night cost does not increase under treatment.
- The frequency lift fades from +36.6% in week 1 to approximately zero by week 8.

See `reports/preliminary_analysis.md` for methods, arm metrics, city economics, novelty analysis and limitations. All 12 official questions are answered in `reports/12_business_questions.md`, with the full DuckDB query set in `sql/12_business_questions.sql`.

## Repository structure

```text
zippto-night-owl/
├── dashboard/
│   └── app.py                         # Streamlit dashboard
├── data/
│   ├── raw/                           # Raw ZIP intentionally not committed
│   └── processed/                     # Reproducible analysis outputs
├── reports/
│   ├── data_quality_audit.md          # M1: issue counts, fixes, before/after
│   ├── preliminary_analysis.md        # M2/M4: economics and experiment
│   ├── cfo_memo_preliminary.md        # M6: one-page CFO memo
│   ├── ai_judgment.md                 # M7: where AI helped / failed / checks
│   ├── demand_forecast.md             # Bonus: four-week demand forecast
│   └── 12_business_questions.md       # M3: all 12 official answers
├── sql/
│   ├── 00_create_views.sql
│   ├── 01_data_quality_checks.sql
│   ├── 02_unit_economics.sql
│   ├── 03_experiment_readout.sql
│   ├── 04_bonus_daytime_spillover.sql
│   ├── 12_business_questions.sql      # M3: executable Q01-Q12 queries
│   └── 12_business_questions_template.sql # pointer to completed query file
├── src/
│   ├── run_analysis.py                # Cleaning + core analysis pipeline
│   ├── forecast_night_demand.py       # Exploratory four-week forecast
│   └── build_report_docx.py            # Rebuild editable report and figures
├── tests/
│   └── test_outputs.py                # Output reconciliation tests
├── SUBMISSION_GUIDE.md                # GitHub / Streamlit publishing and walkthrough checklist
└── requirements.txt
```

## Reproduce locally

Python 3.11 or 3.12 is recommended.

### 1. Create an environment and install dependencies

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Place the supplied dataset

Download the official `zippto_night_owl_v1.zip` release and place it at:

```text
data/raw/zippto_night_owl_v1.zip
```

The raw ZIP and extracted source tables are ignored by Git to avoid duplicating the competition data. The cleaned, compressed full-history analytical table is versioned for SQL reproducibility. The Streamlit app reads the smaller `dashboard_orders_8w.csv.gz` launch-window extract to reduce memory use.

### 3. Run the cleaning and analysis pipeline

```powershell
python src/run_analysis.py --zip data/raw/zippto_night_owl_v1.zip
python src/forecast_night_demand.py
```

The pipeline writes cleaned orders and analysis outputs to `data/processed/`, and audit / analysis Markdown files to `reports/`.

### 4. Run tests

```powershell
pytest -q
```

### 5. Start the dashboard

```powershell
streamlit run dashboard/app.py
```

The dashboard loads `data/processed/dashboard_orders_8w.csv.gz` (the compact 8-week extract) and includes city, hour-band, experiment-week and experiment-group filters; a Night Owl eligibility toggle; order, GMV, AOV, contribution margin, repeat-rate and on-time metrics; weekly trends; city/hour economics; forecast view; and order-level drill-down.

## SQL workflow

The raw ZIP and extracted source CSVs are not committed. On a fresh clone, download the official `zippto_night_owl_v1.zip` and place it at `data/raw/zippto_night_owl_v1.zip`, then run `python src/run_analysis.py --zip data/raw/zippto_night_owl_v1.zip` from the repository root. This extracts the source tables and regenerates the cleaned analysis outputs required by DuckDB. Only after that, run `sql/00_create_views.sql` and the M1/M2/M4/bonus SQL files. The `python src/run_m3_queries.py` runner also depends on those raw extracted source files and the processed outputs. The statistical confidence intervals, bootstrap comparisons, p-values and baseline-adjusted regression are calculated in the reproducible Python pipeline and saved under `data/processed/`.

Example:

```powershell
python -c "import duckdb; c=duckdb.connect(); c.execute(open('sql/00_create_views.sql', encoding='utf-8').read()); print(c.execute(open('sql/02_unit_economics.sql', encoding='utf-8').read()).fetchall())"
```

Run the complete question set one query at a time and print all 12 result sets with:

```powershell
python src/run_m3_queries.py
```

This script creates the views from `sql/00_create_views.sql` and executes the 12 labelled query blocks in `sql/12_business_questions.sql` in one DuckDB session.

## Data-quality decisions (M1)

- Deduplicate on `order_id` only after reconciling every duplicate group on normalized timestamp and business attributes.
- Prefer the `app` row when a matching `app` / `legacy_pos` duplicate exists.
- Interpret naive `app` timestamps as IST; parse `legacy_pos` timestamps as UTC and convert to IST.
- Normalize 13 city labels; nine noncanonical aliases affecting 102,359 rows map to Bengaluru, Mumbai, Gurugram and Hyderabad.
- Exclude test orders using `is_test` after deduplication.
- Preserve negative-GMV `REFUNDED` rows as negative net-revenue adjustments; link all 10,005 clean refund rows to their delivered parents using the `-R` suffix (zero orphans), attribute to the original order time/city/experiment, and do not count them as delivered orders or charge another rider/packaging cost.
- Do not treat missing `delivered_minutes` on non-delivered statuses as zero.

See `reports/data_quality_audit.md` for the before/after counts and documented limitations.

## Financial definition (M2)

The supplied cost sheet defines:

```text
Net revenue = 22% × (GMV − discount) + delivery fee
Contribution margin = net revenue − rider cost − packaging cost − allocated night-store cost
```

Rider cost is joined by local IST hour. Packaging is ₹7 per delivered order. Night-store fixed cost is ₹2,300 per night per night-enabled store, allocated over that store-night's delivered Night Owl orders. Refunds reverse net revenue; they do not create a second delivery cost.

Night Owl eligibility is 00:00–03:59 IST at a `night_enabled` store in the 56-day window **28 Sep–22 Nov 2026 inclusive**.

## Experiment method (M4)

- Randomization unit: customer; all 42,000 assigned customers remain in denominators, including zero-order users.
- Primary conversion: at least one successful delivered Night Owl order during the 56-day window.
- Secondary measures: night frequency, AOV, daytime order frequency and contribution margin.
- Conversion uses a two-proportion test; per-customer outcomes use Welch tests; AOV and CM/order use customer-cluster bootstrap intervals; baseline-adjusted HC3 regressions are sensitivity checks.
- Novelty is assessed week by week over the eight launch weeks.

Read `reports/preliminary_analysis.md` for the results and the randomization diagnostics. All M3 answers are in `reports/12_business_questions.md`.

## Known limitations and assumptions

1. The ZIP has no separate items or promotions dimension; item-level margin and richer promo attribution cannot be validated.
2. Refunds are linked to parent delivered orders through the `-R` suffix and attributed to parent order time/city. This is specific to the supplied dataset convention and should be validated if source IDs change.
3. Acquisition cost, shrinkage, inventory, customer-support and lifetime-value data are not supplied.
4. The four-week forecast is an exploratory weekday-plus-linear-trend baseline trained on only 56 launch days; it is not holiday/weather-aware.
5. All 12 official business questions are answered in `reports/12_business_questions.md`; full executable query text is in `sql/12_business_questions.sql`.

## AI-use disclosure

AI assistance was used for scaffolding, debugging, analysis review and report/dashboard drafting. The data transformations and results are reproducible from the supplied dataset. The first generic timestamp-parsing approach was wrong for the app source; that mistake and the source-aware correction are recorded in `reports/ai_judgment.md`.
## Submission links

- **Public GitHub repository:** https://github.com/johan8124/zippto-night-owl
- **Live Streamlit dashboard:** https://zippto-night-owl-johan8124.streamlit.app/
- **Final analysis report (PDF):** https://github.com/johan8124/zippto-night-owl/blob/main/reports/Zippto_Night_Owl_Analysis_Report.pdf
- **Editable report (DOCX):** https://github.com/johan8124/zippto-night-owl/blob/main/reports/Zippto_Night_Owl_Analysis_Report.docx
- **All 12 business questions:** `reports/12_business_questions.md`

## Where AI was not used

- The deployed Streamlit dashboard has no LLM, model endpoint or external AI call at runtime. Its filters, KPIs, tables, charts, drill-down and CSV export run through deterministic Python, pandas, Plotly and Streamlit code.
- No synthetic or AI-generated source records were added. The analysis uses the supplied CSV/JSON data, with explicit cleaning and attribution rules.
- The numeric outputs are calculated by executable Python/DuckDB and statistical routines. Confidence intervals and significance tests are produced by scripted statistical methods; the four-week forecast is a weekday-plus-linear-trend OLS model, not a generative AI prediction.
- AI assistance was used during development and review, but it does not make row-level decisions or generate dashboard metrics when the app runs.
