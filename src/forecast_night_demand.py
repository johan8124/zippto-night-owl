"""Exploratory four-week night-demand forecast from the observed eight-week launch period.

Method: OLS with day-of-week fixed effects and a linear time trend, fitted separately
for each city and for all cities combined. HC3 robust covariance is used for mean
confidence intervals; observation prediction intervals include residual variance.
This is a short-horizon baseline, not a causal or event-aware forecast.
"""
from __future__ import annotations

from pathlib import Path
import argparse

import pandas as pd
import statsmodels.formula.api as smf

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "data" / "processed" / "clean_orders.csv.gz"
OUTPUT = ROOT / "data" / "processed" / "night_demand_forecast_4w.csv"
REPORT = ROOT / "reports" / "demand_forecast.md"


def forecast_group(daily: pd.DataFrame, group_name: str, forecast_dates: pd.DatetimeIndex) -> pd.DataFrame:
    hist = daily.copy().sort_values("date")
    start = hist["date"].min()
    hist["trend_day"] = (hist["date"] - start).dt.days
    hist["dow"] = hist["date"].dt.dayofweek.astype(str)

    model = smf.ols("orders ~ trend_day + C(dow)", data=hist).fit(cov_type="HC3")
    future = pd.DataFrame({"date": forecast_dates})
    future["trend_day"] = (future["date"] - start).dt.days
    future["dow"] = future["date"].dt.dayofweek.astype(str)
    pred = model.get_prediction(future).summary_frame(alpha=0.05)

    out = future[["date"]].copy()
    out["scope"] = group_name
    out["forecast_orders"] = pred["mean"].clip(lower=0).round(1).to_numpy()
    out["mean_ci95_low"] = pred["mean_ci_lower"].clip(lower=0).round(1).to_numpy()
    out["mean_ci95_high"] = pred["mean_ci_upper"].clip(lower=0).round(1).to_numpy()
    out["prediction_interval95_low"] = pred["obs_ci_lower"].clip(lower=0).round(1).to_numpy()
    out["prediction_interval95_high"] = pred["obs_ci_upper"].clip(lower=0).round(1).to_numpy()
    out["model_r_squared"] = float(model.rsquared)
    out["trend_orders_per_day"] = float(model.params.get("trend_day", 0.0))
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=INPUT)
    args = parser.parse_args()
    if not args.input.exists():
        raise FileNotFoundError(f"Missing {args.input}; run src/run_analysis.py first.")

    df = pd.read_csv(args.input, compression="gzip", low_memory=False)
    df["date_ist"] = pd.to_datetime(df["date_ist"], errors="coerce")
    df["in_8wk_window"] = df["in_8wk_window"].astype(str).str.lower().eq("true")
    df["night_eligible"] = df["night_eligible"].astype(str).str.lower().eq("true")
    observed = df.loc[
        df["in_8wk_window"] & df["night_eligible"] & df["status"].eq("DELIVERED")
    ].copy()

    last_observed = pd.Timestamp("2026-11-22")
    history_dates = pd.date_range("2026-09-28", last_observed, freq="D")
    future_dates = pd.date_range(last_observed + pd.Timedelta(days=1), periods=28, freq="D")
    cities = sorted(observed["city_final"].dropna().unique().tolist())
    outputs: list[pd.DataFrame] = []

    city_daily = observed.groupby(["date_ist", "city_final"])["order_id"].nunique()
    for city in cities:
        counts = city_daily.xs(city, level="city_final") if city in city_daily.index.get_level_values("city_final") else pd.Series(dtype=float)
        hist = pd.DataFrame({"date": history_dates})
        hist["orders"] = hist["date"].map(counts).fillna(0).astype(float)
        outputs.append(forecast_group(hist, city, future_dates))

    total_daily = observed.groupby("date_ist")["order_id"].nunique()
    hist_total = pd.DataFrame({"date": history_dates})
    hist_total["orders"] = hist_total["date"].map(total_daily).fillna(0).astype(float)
    outputs.append(forecast_group(hist_total, "All cities", future_dates))

    result = pd.concat(outputs, ignore_index=True)
    result.to_csv(OUTPUT, index=False)

    total = result.loc[result["scope"].eq("All cities")]
    forecast_sum = float(total["forecast_orders"].sum())
    low_sum = float(total["prediction_interval95_low"].sum())
    high_sum = float(total["prediction_interval95_high"].sum())
    weekly = observed.groupby(pd.Grouper(key="date_ist", freq="W-SUN"))["order_id"].nunique()
    md = [
        "# Four-week night-demand forecast (exploratory)",
        "",
        "**Forecast horizon:** 23 Nov–20 Dec 2026, immediately after the 56-day launch analysis window.",
        "**Target:** delivered orders between 00:00 and 03:59 IST at night-enabled stores.",
        "",
        "## Method",
        "",
        "Daily delivered night orders are modelled separately by city and in total using OLS with day-of-week fixed effects and a linear trend. HC3 robust standard errors are used for confidence intervals on the expected mean; prediction intervals additionally include residual variation. The training window is the eight complete launch weeks (28 Sep–22 Nov 2026).",
        "",
        "This is an exploratory baseline: only 56 daily observations are available, no holiday/weather/stockout/marketing regressors are provided, and the model assumes weekday patterns and the fitted short-term trend continue. Prediction intervals should be preferred to the narrower mean confidence intervals when planning capacity.",
        "",
        "## All-city forecast",
        "",
        f"- Expected 28-day delivered night orders: **{forecast_sum:,.0f}**.",
        f"- Sum of daily 95% prediction-interval lower bounds: **{low_sum:,.0f}**.",
        f"- Sum of daily 95% prediction-interval upper bounds: **{high_sum:,.0f}**.",
        "- These summed bounds are conservative planning bands, not a formally calibrated 28-day aggregate interval because daily errors may be correlated.",
        "",
        "## Observed weekly demand",
        "",
        "| Week ending | Delivered night orders |",
        "|---|---:|",
    ]
    for dt, value in weekly.items():
        md.append(f"| {dt.date()} | {int(value):,} |")
    md += [
        "",
        "## City-level outputs",
        "",
        "The daily point forecasts and 95% intervals by city are in `data/processed/night_demand_forecast_4w.csv`.",
        "",
        "## Decision use",
        "",
        "Use this to create a provisional rider/store capacity baseline, not to justify expansion. The current Night Owl economics remain negative after fixed store-night cost; a demand forecast does not establish profitability.",
    ]
    REPORT.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT}")
    print(f"Wrote {REPORT}")
    print(f"Forecast expected all-city orders: {forecast_sum:,.0f}")


if __name__ == "__main__":
    main()
