# Four-week night-demand forecast (exploratory)

**Forecast horizon:** 23 Nov–20 Dec 2026, immediately after the 56-day launch analysis window.
**Target:** delivered orders between 00:00 and 03:59 IST at night-enabled stores.

## Method

Daily delivered night orders are modelled separately by city and in total using OLS with day-of-week fixed effects and a linear trend. HC3 robust standard errors are used for confidence intervals on the expected mean; prediction intervals additionally include residual variation. The training window is the eight complete launch weeks (28 Sep–22 Nov 2026).

This is an exploratory baseline: only 56 daily observations are available, no holiday/weather/stockout/marketing regressors are provided, and the model assumes weekday patterns and the fitted short-term trend continue. Prediction intervals should be preferred to the narrower mean confidence intervals when planning capacity.

## All-city forecast

- Expected 28-day delivered night orders: **13,433**.
- Sum of daily 95% prediction-interval lower bounds: **11,841**.
- Sum of daily 95% prediction-interval upper bounds: **15,025**.
- These summed bounds are conservative planning bands, not a formally calibrated 28-day aggregate interval because daily errors may be correlated.

## Observed weekly demand

| Week ending | Delivered night orders |
|---|---:|
| 2026-10-04 | 3,946 |
| 2026-10-11 | 3,766 |
| 2026-10-18 | 3,791 |
| 2026-10-25 | 3,560 |
| 2026-11-01 | 3,538 |
| 2026-11-08 | 3,637 |
| 2026-11-15 | 3,567 |
| 2026-11-22 | 3,538 |

## City-level outputs

The daily point forecasts and 95% intervals by city are in `data/processed/night_demand_forecast_4w.csv`.

## Decision use

Use this to create a provisional rider/store capacity baseline, not to justify expansion. The current Night Owl economics remain negative after fixed store-night cost; a demand forecast does not establish profitability.
