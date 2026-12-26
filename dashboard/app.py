from __future__ import annotations

from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "processed" / "clean_orders.csv.gz"

st.set_page_config(page_title="Zippto Night Owl | CFO Dashboard", page_icon="🦉", layout="wide")

st.markdown(
    """
    <style>
      .block-container {padding-top: 1.3rem; padding-bottom: 2rem;}
      [data-testid="stMetric"] {background: rgba(128,128,128,.07); border: 1px solid rgba(128,128,128,.18); padding: 14px 16px; border-radius: 12px;}
      .small-note {font-size: .88rem; opacity: .78;}
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("🦉 Zippto Night Owl")
st.caption("8-week Night Owl launch window · 16-week source history used for pre-period checks · INR")

@st.cache_data(show_spinner="Loading cleaned analysis data…")
def load_data() -> pd.DataFrame:
    if not DATA_PATH.exists():
        raise FileNotFoundError(
            f"Missing {DATA_PATH}. Run `python src/run_analysis.py --zip data/raw/zippto_night_owl_v1.zip` first."
        )
    df = pd.read_csv(DATA_PATH, compression="gzip", low_memory=False)
    df["date_ist"] = pd.to_datetime(df["date_ist"], errors="coerce")
    for col in ["is_test", "in_8wk_window", "night_enabled", "is_night_window", "night_eligible"]:
        if col in df:
            if df[col].dtype == object:
                df[col] = df[col].astype(str).str.lower().map({"true": True, "false": False})
            else:
                df[col] = df[col].astype(bool)
    df["week_index_from_launch"] = pd.to_numeric(df["week_index_from_launch"], errors="coerce")
    for col in ["gmv", "discount", "delivery_fee", "net_revenue", "rider_cost", "packaging_cost", "store_cost_alloc", "contribution_margin", "delivered_minutes", "promised_minutes"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df

try:
    data = load_data()
except Exception as exc:  # noqa: BLE001
    st.error(str(exc))
    st.stop()

window = data.loc[data["in_8wk_window"]].copy()
if window.empty:
    st.warning("No records were found in the eight-week experiment window.")
    st.stop()

st.sidebar.header("Explore the data")
city_options = sorted(window["city_final"].dropna().unique().tolist())
selected_cities = st.sidebar.multiselect("City", city_options, default=city_options)
hour_options = [x for x in ["00-03", "04-07", "08-11", "12-15", "16-19", "20-23"] if x in window["hour_band"].unique()]
selected_hours = st.sidebar.multiselect("Hour band (IST)", hour_options, default=hour_options)
week_options = sorted(int(x) for x in window["week_index_from_launch"].dropna().unique())
selected_weeks = st.sidebar.multiselect("Experiment week", week_options, default=week_options, format_func=lambda x: f"Week {x}")
group_options = [x for x in ["control", "free_delivery"] if x in window["experiment_group"].unique()]
selected_groups = st.sidebar.multiselect("Experiment group", group_options, default=group_options)
night_only = st.sidebar.checkbox("Night Owl service only (00:00–04:00 at enabled stores)", value=False)

filtered = window[
    window["city_final"].isin(selected_cities)
    & window["hour_band"].isin(selected_hours)
    & window["week_index_from_launch"].isin(selected_weeks)
    & window["experiment_group"].isin(selected_groups)
].copy()
if night_only:
    filtered = filtered.loc[filtered["night_eligible"]]

st.markdown(
    '<p class="small-note">Order counts, GMV and AOV use delivered orders. Contribution margin includes negative refund revenue adjustments, with fixed night-store cost allocated to eligible delivered night orders. Repeat rate is the share of purchasing customers with at least two delivered orders in the selected slice.</p>',
    unsafe_allow_html=True,
)

if filtered.empty:
    st.warning("No records match these filters. Widen the selection to see results.")
    st.stop()

delivered = filtered.loc[filtered["status"].eq("DELIVERED")].copy()
refunds = filtered.loc[filtered["status"].eq("REFUNDED")].copy()
orders_n = int(delivered["order_id"].nunique())
gmv = float(delivered["gmv"].sum())
aov = gmv / orders_n if orders_n else 0.0
cm_total = float(filtered["contribution_margin"].sum())
cm_per_order = cm_total / orders_n if orders_n else 0.0
customer_order_counts = delivered.groupby("customer_id")["order_id"].nunique()
repeat_rate = float((customer_order_counts >= 2).mean() * 100) if len(customer_order_counts) else 0.0
on_time_base = delivered.dropna(subset=["delivered_minutes", "promised_minutes"])
on_time = float((on_time_base["delivered_minutes"] <= on_time_base["promised_minutes"]).mean() * 100) if len(on_time_base) else 0.0

k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Delivered orders", f"{orders_n:,}")
k2.metric("GMV", f"₹{gmv:,.0f}")
k3.metric("AOV", f"₹{aov:,.2f}")
k4.metric("Contribution margin", f"₹{cm_total:,.0f}")
k5.metric("CM / delivered order", f"₹{cm_per_order:,.2f}")
k6.metric("Repeat rate", f"{repeat_rate:.1f}%")
st.metric("On-time delivery", f"{on_time:.1f}%", help=f"{len(on_time_base):,} delivered orders had both promised and actual delivery minutes.")

left, right = st.columns([1.25, 1])
with left:
    st.subheader("Weekly demand and contribution")
    if not delivered.empty:
        weekly = filtered.groupby("week_index_from_launch", as_index=False).agg(
            contribution_margin_inr=("contribution_margin", "sum"),
        )
        weekly_delivered = delivered.groupby("week_index_from_launch", as_index=False).agg(
            delivered_orders=("order_id", "nunique"),
        )
        weekly = weekly.merge(weekly_delivered, on="week_index_from_launch", how="left")
        weekly["delivered_orders"] = weekly["delivered_orders"].fillna(0).astype(int)
        fig = px.line(
            weekly, x="week_index_from_launch", y="delivered_orders", markers=True,
            labels={"week_index_from_launch": "Experiment week", "delivered_orders": "Delivered orders"},
        )
        fig.update_layout(height=340, margin=dict(l=10, r=10, t=20, b=10), xaxis=dict(dtick=1))
        st.plotly_chart(fig, use_container_width=True)
        fig_cm = px.bar(
            weekly, x="week_index_from_launch", y="contribution_margin_inr",
            labels={"week_index_from_launch": "Experiment week", "contribution_margin_inr": "Contribution margin (₹)"},
        )
        fig_cm.update_layout(height=280, margin=dict(l=10, r=10, t=20, b=10), xaxis=dict(dtick=1))
        st.plotly_chart(fig_cm, use_container_width=True)
    else:
        st.info("No delivered orders in the selected slice.")

with right:
    st.subheader("Contribution by city")
    city_summary = filtered.groupby("city_final", as_index=False).agg(
        contribution_margin_inr=("contribution_margin", "sum"),
        delivered_orders=("order_id", lambda s: s[filtered.loc[s.index, "status"].eq("DELIVERED")].nunique()),
    )
    city_summary["cm_per_order"] = city_summary["contribution_margin_inr"] / city_summary["delivered_orders"].replace(0, pd.NA)
    fig_city = px.bar(
        city_summary, x="city_final", y="contribution_margin_inr", color="contribution_margin_inr",
        color_continuous_scale="RdYlGn", labels={"city_final": "City", "contribution_margin_inr": "Contribution margin (₹)"},
    )
    fig_city.update_layout(height=340, margin=dict(l=10, r=10, t=20, b=10), coloraxis_showscale=False)
    st.plotly_chart(fig_city, use_container_width=True)
    st.dataframe(city_summary.rename(columns={"city_final": "City", "contribution_margin_inr": "CM (₹)", "delivered_orders": "Delivered orders", "cm_per_order": "CM / order (₹)"}).round(2), hide_index=True, use_container_width=True)

st.subheader("Hour-band economics")
hour_summary = filtered.groupby("hour_band", as_index=False).agg(
    contribution_margin_inr=("contribution_margin", "sum"),
    net_revenue_inr=("net_revenue", "sum"),
    rider_cost_inr=("rider_cost", "sum"),
    packaging_cost_inr=("packaging_cost", "sum"),
    store_cost_inr=("store_cost_alloc", "sum"),
)
orders_by_band = delivered.groupby("hour_band")["order_id"].nunique().rename("delivered_orders")
hour_summary = hour_summary.merge(orders_by_band, on="hour_band", how="left").fillna({"delivered_orders": 0})
hour_summary["cm_per_order"] = hour_summary["contribution_margin_inr"] / hour_summary["delivered_orders"].replace(0, pd.NA)
fig_hour = px.bar(hour_summary, x="hour_band", y="cm_per_order", color="cm_per_order", color_continuous_scale="RdYlGn",
                  labels={"hour_band": "Hour band (IST)", "cm_per_order": "CM per delivered order (₹)"})
fig_hour.update_layout(height=310, margin=dict(l=10, r=10, t=20, b=10), coloraxis_showscale=False)
st.plotly_chart(fig_hour, use_container_width=True)

st.subheader("Four-week night demand forecast")
forecast_path = ROOT / "data" / "processed" / "night_demand_forecast_4w.csv"
if forecast_path.exists():
    forecast = pd.read_csv(forecast_path, parse_dates=["date"])
    forecast_scopes = [x for x in selected_cities if x in forecast["scope"].unique()]
    forecast_view = forecast.loc[forecast["scope"].isin(forecast_scopes)].copy()
    if forecast_view.empty:
        st.info("Select at least one city to view its forecast.")
    else:
        fig_forecast = px.line(
            forecast_view, x="date", y="forecast_orders", color="scope", markers=True,
            labels={"date": "Forecast date", "forecast_orders": "Expected delivered night orders", "scope": "City"},
        )
        fig_forecast.update_layout(height=320, margin=dict(l=10, r=10, t=20, b=10))
        st.plotly_chart(fig_forecast, use_container_width=True)
        st.caption("Exploratory weekday + linear-trend baseline trained on 28 Sep–22 Nov 2026. Prediction intervals are available in the downloadable forecast CSV; no holiday, weather or stockout inputs were supplied.")
else:
    st.info("Run `python src/forecast_night_demand.py` to create the forecast output.")

st.subheader("Order-level drill-down")
show_cols = ["order_id", "date_ist", "local_dt", "city_final", "store_id", "customer_id", "experiment_group", "hour_band", "status", "gmv", "discount", "delivery_fee", "net_revenue", "rider_cost", "packaging_cost", "store_cost_alloc", "contribution_margin", "promised_minutes", "delivered_minutes"]
show_cols = [c for c in show_cols if c in filtered.columns]
status_filter = st.multiselect("Status", sorted(filtered["status"].dropna().unique()), default=sorted(filtered["status"].dropna().unique()))
drill = filtered.loc[filtered["status"].isin(status_filter), show_cols].sort_values("date_ist", ascending=False)
st.dataframe(drill.head(2000), hide_index=True, use_container_width=True)
st.caption(f"Showing up to 2,000 of {len(drill):,} matching rows. {len(refunds):,} refund rows are included in the contribution-margin calculation for this filtered slice.")

st.download_button(
    "Download filtered data (CSV)",
    data=drill.to_csv(index=False).encode("utf-8"),
    file_name="zippto_night_owl_filtered.csv",
    mime="text/csv",
)

with st.expander("Metric definitions and interpretation"):
    st.markdown(
        """
        - **GMV:** sum of GMV on delivered orders, before discounts.
        - **AOV:** delivered-order GMV divided by delivered orders.
        - **Contribution margin:** net revenue on delivered/refunded rows minus rider, packaging and allocated night-store costs. Refund rows reverse revenue; they do not incur a second delivery or packaging cost.
        - **Repeat rate:** customers with at least two delivered orders divided by customers with at least one delivered order in the current filtered slice.
        - **On-time:** delivered orders where actual minutes are less than or equal to promised minutes, among rows with both fields present.
        - **Night Owl only:** 00:00–03:59 IST orders at night-enabled stores in the 8-week experiment window.

        The exact 12 prompt questions were not included in the supplied brief text or dataset archive; the question-answer section must be completed against the official prompt before submission.
        """
    )
