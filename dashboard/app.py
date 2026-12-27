from __future__ import annotations

from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "processed" / "dashboard_orders_8w.csv.gz"
FORECAST_PATH = ROOT / "data" / "processed" / "night_demand_forecast_4w.csv"

st.set_page_config(
    page_title="Zippto Night Owl | CFO Dashboard",
    page_icon="🦉",
    layout="wide",
)

st.markdown(
    """
    <style>
      .block-container {padding-top: 1.3rem; padding-bottom: 2rem;}
      [data-testid="stMetric"] {
        background: rgba(128,128,128,.07);
        border: 1px solid rgba(128,128,128,.18);
        padding: 14px 16px;
        border-radius: 12px;
      }
      .small-note {font-size: .88rem; opacity: .78;}
    </style>
    """,
    unsafe_allow_html=True,
)


def format_inr_compact(value: float) -> str:
    """Format rupee totals so they remain legible in KPI cards."""
    sign = "-₹" if value < 0 else "₹"
    amount = abs(float(value))
    if amount >= 10_000_000:
        return f"{sign}{amount / 10_000_000:.2f} Cr"
    if amount >= 100_000:
        return f"{sign}{amount / 100_000:.2f} L"
    if amount >= 1_000:
        return f"{sign}{amount / 1_000:.1f} K"
    return f"{sign}{amount:,.0f}"


@st.cache_resource(show_spinner="Loading compact, cleaned order data…")
def load_data() -> pd.DataFrame:
    """Load only dashboard columns and the 8-week launch window.

    The returned DataFrame is shared read-only across Streamlit sessions.
    Do not modify it in-place below; all filtered operations create small slices.
    """
    if not DATA_PATH.exists():
        raise FileNotFoundError(
            f"Missing {DATA_PATH}. The repository must include the processed file."
        )

    usecols = [
        "order_id", "status", "gmv", "discount", "delivery_fee", "promised_minutes",
        "delivered_minutes", "local_dt", "net_revenue", "rider_cost", "packaging_cost",
        "store_cost_alloc", "contribution_margin", "analysis_customer_id", "analysis_store_id",
        "analysis_city_final", "analysis_local_dt", "analysis_date_ist", "analysis_hour_ist",
        "analysis_week_index_from_launch", "analysis_hour_band", "analysis_in_8wk_window",
        "analysis_experiment_group", "analysis_night_eligible",
    ]
    dtype = {
        "status": "category",
        "analysis_customer_id": "category",
        "analysis_store_id": "category",
        "analysis_city_final": "category",
        "analysis_hour_band": "category",
        "analysis_experiment_group": "category",
        "promised_minutes": "int16",
        "analysis_hour_ist": "int8",
        "analysis_week_index_from_launch": "int8",
        "analysis_in_8wk_window": "bool",
        "analysis_night_eligible": "bool",
    }

    df = pd.read_csv(
        DATA_PATH,
        compression="gzip",
        usecols=usecols,
        dtype=dtype,
        parse_dates=["local_dt", "analysis_local_dt", "analysis_date_ist"],
        low_memory=False,
    )

    # This compact extract is already restricted to the eight-week launch cohort.
    # The full 16-week cleaned source remains available in clean_orders.csv.gz.
    return df


st.title("🦉 Zippto Night Owl")
st.caption("8-week Night Owl launch window · 16-week source history retained for pre-period analysis · INR")

try:
    data = load_data()
except Exception as exc:  # noqa: BLE001
    st.error(f"Could not load the dashboard data: {exc}")
    st.stop()

st.sidebar.header("Explore the data")
city_options = sorted(data["analysis_city_final"].dropna().astype(str).unique().tolist())
hour_order = ["00-03", "04-07", "08-11", "12-15", "16-19", "20-23"]
hour_options = [x for x in hour_order if x in data["analysis_hour_band"].astype(str).unique()]
week_options = sorted(int(x) for x in data["analysis_week_index_from_launch"].dropna().unique())
group_options = [x for x in ["control", "free_delivery"] if x in data["analysis_experiment_group"].astype(str).unique()]

selected_cities = st.sidebar.multiselect("City", city_options, default=city_options)
selected_hours = st.sidebar.multiselect("Hour band (IST)", hour_options, default=hour_options)
selected_weeks = st.sidebar.multiselect(
    "Experiment week", week_options, default=week_options,
    format_func=lambda x: f"Week {x}",
)
selected_groups = st.sidebar.multiselect("Experiment group", group_options, default=group_options)
night_only = st.sidebar.checkbox(
    "Night Owl service only (00:00–04:00 at enabled stores)", value=True
)

# Build one row mask, then materialize only one filtered DataFrame.
mask = (
    data["analysis_city_final"].astype(str).isin(selected_cities)
    & data["analysis_hour_band"].astype(str).isin(selected_hours)
    & data["analysis_week_index_from_launch"].isin(selected_weeks)
    & data["analysis_experiment_group"].astype(str).isin(selected_groups)
)
if night_only:
    mask &= data["analysis_night_eligible"]
filtered = data.loc[mask]

st.markdown(
    '<p class="small-note">Order counts, GMV and AOV use delivered orders. Refund revenue is attributed to the original delivered order using the -R order_id link; fixed night-store costs include all enabled store-nights. Repeat rate is the share of purchasing customers with at least two delivered orders in the selected slice.</p>',
    unsafe_allow_html=True,
)

if filtered.empty:
    st.warning("No records match these filters. Widen the selection to see results.")
    st.stop()

# Use boolean masks rather than keeping multiple full-width DataFrame copies.
delivered_mask = filtered["status"].astype(str).eq("DELIVERED")
delivered = filtered.loc[delivered_mask, ["order_id", "analysis_customer_id", "gmv", "delivered_minutes", "promised_minutes", "analysis_week_index_from_launch", "analysis_city_final", "analysis_hour_band"]]
orders_n = int(delivered["order_id"].nunique())
gmv = float(delivered["gmv"].sum())
aov = gmv / orders_n if orders_n else 0.0
cm_total = float(filtered["contribution_margin"].sum())
cm_per_order = cm_total / orders_n if orders_n else 0.0

customer_order_counts = delivered.groupby("analysis_customer_id", observed=True)["order_id"].nunique()
repeat_rate = float((customer_order_counts >= 2).mean() * 100) if len(customer_order_counts) else 0.0
on_time_base = delivered.dropna(subset=["delivered_minutes", "promised_minutes"])
on_time = (
    float((on_time_base["delivered_minutes"] <= on_time_base["promised_minutes"]).mean() * 100)
    if len(on_time_base) else 0.0
)

k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Delivered orders", f"{orders_n:,}")
k2.metric("GMV", format_inr_compact(gmv), help=f"Exact delivered-order GMV: ₹{gmv:,.2f}")
k3.metric("AOV", f"₹{aov:,.2f}")
k4.metric("Contribution margin", format_inr_compact(cm_total), help=f"Exact contribution margin: ₹{cm_total:,.2f}")
k5.metric("CM / delivered order", f"{'-' if cm_per_order < 0 else ''}₹{abs(cm_per_order):,.2f}")
k6.metric("Repeat rate", f"{repeat_rate:.1f}%")
st.metric(
    "On-time delivery", f"{on_time:.1f}%",
    help=f"{len(on_time_base):,} delivered orders had both promised and actual delivery minutes.",
)

if cm_total < 0:
    st.warning(
        f"The selected slice is contribution-negative: {format_inr_compact(cm_total)} total, "
        f"{'-' if cm_per_order < 0 else ''}₹{abs(cm_per_order):,.2f} per delivered order."
    )
else:
    st.success(
        f"The selected slice is contribution-positive: {format_inr_compact(cm_total)} total, "
        f"₹{cm_per_order:,.2f} per delivered order."
    )

left, right = st.columns([1.25, 1])
with left:
    st.subheader("Weekly demand and contribution")
    weekly_cm = filtered.groupby("analysis_week_index_from_launch", observed=True).agg(
        contribution_margin_inr=("contribution_margin", "sum")
    )
    weekly_orders = delivered.groupby("analysis_week_index_from_launch", observed=True)["order_id"].nunique().rename("delivered_orders")
    weekly = weekly_cm.join(weekly_orders, how="left").fillna({"delivered_orders": 0}).reset_index()
    weekly["week_label"] = weekly["analysis_week_index_from_launch"].map(lambda x: f"Week {int(x)}")
    week_order = [f"Week {i}" for i in range(1, 9)]

    fig = px.line(
        weekly, x="week_label", y="delivered_orders", markers=True,
        category_orders={"week_label": week_order},
        labels={"week_label": "Experiment week", "delivered_orders": "Delivered orders"},
    )
    fig.update_layout(height=330, margin=dict(l=10, r=10, t=20, b=10))
    st.plotly_chart(fig, use_container_width=True)

    weekly["cm_sign"] = ["Negative CM" if x < 0 else "Positive CM" for x in weekly["contribution_margin_inr"]]
    fig_cm = px.bar(
        weekly, x="week_label", y="contribution_margin_inr", color="cm_sign",
        category_orders={"week_label": week_order},
        color_discrete_map={"Negative CM": "#D9534F", "Positive CM": "#2E8B57"},
        labels={"week_label": "Experiment week", "contribution_margin_inr": "Contribution margin (₹)", "cm_sign": "Margin status"},
    )
    fig_cm.update_layout(height=270, margin=dict(l=10, r=10, t=20, b=10), legend_title_text="")
    st.plotly_chart(fig_cm, use_container_width=True)

with right:
    st.subheader("Contribution by city")
    city_cm = filtered.groupby("analysis_city_final", observed=True)["contribution_margin"].sum().rename("contribution_margin_inr")
    city_orders = delivered.groupby("analysis_city_final", observed=True)["order_id"].nunique().rename("delivered_orders")
    city_summary = city_cm.to_frame().join(city_orders, how="left").fillna({"delivered_orders": 0}).reset_index()
    city_summary["city_final"] = city_summary["analysis_city_final"].astype(str)
    city_summary["cm_per_order"] = city_summary["contribution_margin_inr"] / city_summary["delivered_orders"].replace(0, pd.NA)
    city_summary["cm_sign"] = ["Negative CM" if x < 0 else "Positive CM" for x in city_summary["contribution_margin_inr"]]
    fig_city = px.bar(
        city_summary, x="city_final", y="contribution_margin_inr", color="cm_sign",
        color_discrete_map={"Negative CM": "#D9534F", "Positive CM": "#2E8B57"},
        labels={"city_final": "City", "contribution_margin_inr": "Contribution margin (₹)", "cm_sign": "Margin status"},
    )
    fig_city.update_layout(height=330, margin=dict(l=10, r=10, t=20, b=10), legend_title_text="")
    st.plotly_chart(fig_city, use_container_width=True)
    st.dataframe(
        city_summary.rename(columns={
            "city_final": "City", "contribution_margin_inr": "CM (₹)",
            "delivered_orders": "Delivered orders", "cm_per_order": "CM / order (₹)",
        }).round(2),
        hide_index=True, use_container_width=True,
    )

st.subheader("Hour-band economics")
hour_cm = filtered.groupby("analysis_hour_band", observed=True)["contribution_margin"].sum().rename("contribution_margin_inr")
hour_orders = delivered.groupby("analysis_hour_band", observed=True)["order_id"].nunique().rename("delivered_orders")
hour_summary = hour_cm.to_frame().join(hour_orders, how="left").fillna({"delivered_orders": 0}).reset_index()
hour_summary["hour_band"] = hour_summary["analysis_hour_band"].astype(str)
hour_summary["cm_per_order"] = hour_summary["contribution_margin_inr"] / hour_summary["delivered_orders"].replace(0, pd.NA)
hour_order = [x for x in ["00-03", "04-07", "08-11", "12-15", "16-19", "20-23"] if x in hour_summary["hour_band"].astype(str).tolist()]
hour_summary["hour_band_label"] = hour_summary["hour_band"].astype(str).str.replace("-", "–", regex=False)
hour_labels = [x.replace("-", "–") for x in hour_order]
hour_summary["cm_sign"] = ["Negative CM" if pd.notna(x) and x < 0 else "Positive CM" for x in hour_summary["cm_per_order"]]
fig_hour = px.bar(
    hour_summary, x="hour_band_label", y="cm_per_order", color="cm_sign",
    category_orders={"hour_band_label": hour_labels},
    color_discrete_map={"Negative CM": "#D9534F", "Positive CM": "#2E8B57"},
    labels={"hour_band_label": "Hour band (IST)", "cm_per_order": "CM per delivered order (₹)", "cm_sign": "Margin status"},
)
fig_hour.update_xaxes(type="category", categoryorder="array", categoryarray=hour_labels)
fig_hour.update_layout(height=300, margin=dict(l=10, r=10, t=20, b=10), legend_title_text="")
st.plotly_chart(fig_hour, use_container_width=True)

st.subheader("Four-week night demand forecast")
if FORECAST_PATH.exists():
    forecast = pd.read_csv(FORECAST_PATH, parse_dates=["date"])
    forecast_scopes = [x for x in selected_cities if x in forecast["scope"].astype(str).unique()]
    forecast_view = forecast.loc[forecast["scope"].isin(forecast_scopes)]
    if forecast_view.empty:
        st.info("Select at least one city to view its forecast.")
    else:
        fig_forecast = px.line(
            forecast_view, x="date", y="forecast_orders", color="scope", markers=True,
            labels={"date": "Forecast date", "forecast_orders": "Expected delivered night orders", "scope": "City"},
        )
        fig_forecast.update_layout(height=310, margin=dict(l=10, r=10, t=20, b=10))
        st.plotly_chart(fig_forecast, use_container_width=True)
        st.caption(
            "Forecast horizon: 23 Nov–20 Dec 2026, the four weeks immediately after the dataset cutoff "
            "(22 Nov 2026). This is an exploratory weekday + linear-trend baseline; prediction intervals "
            "are available in the forecast CSV. No holiday, weather or stockout inputs were supplied."
        )
else:
    st.info("Forecast output is not present in this repository.")

st.subheader("Order-level drill-down")
status_options = sorted(filtered["status"].dropna().astype(str).unique().tolist())
status_filter = st.multiselect("Order status", status_options, default=status_options)
show_cols = [
    "order_id", "local_dt", "analysis_local_dt", "analysis_city_final",
    "analysis_store_id", "analysis_customer_id", "analysis_experiment_group",
    "analysis_hour_band", "status", "gmv", "discount", "delivery_fee",
    "net_revenue", "rider_cost", "packaging_cost", "store_cost_alloc",
    "contribution_margin", "promised_minutes", "delivered_minutes",
]
show_cols = [c for c in show_cols if c in filtered.columns]
drill = filtered.loc[filtered["status"].astype(str).isin(status_filter), show_cols]
drill = drill.nlargest(2000, "analysis_local_dt")
drill = drill.rename(columns={
    "order_id": "Order ID", "local_dt": "Refund / event timestamp (IST)",
    "analysis_local_dt": "Original order timestamp (IST)",
    "analysis_city_final": "Original order city",
    "analysis_store_id": "Original store ID",
    "analysis_customer_id": "Original customer ID",
    "analysis_experiment_group": "Original experiment group",
    "analysis_hour_band": "Original hour band (IST)",
    "status": "Order status", "gmv": "GMV (₹)", "discount": "Discount (₹)",
    "delivery_fee": "Delivery fee (₹)", "net_revenue": "Net revenue (₹)",
    "rider_cost": "Rider cost (₹)", "packaging_cost": "Packaging cost (₹)",
    "store_cost_alloc": "Allocated store cost (₹)", "contribution_margin": "Contribution margin (₹)",
    "promised_minutes": "Promised minutes", "delivered_minutes": "Delivered minutes",
})
st.dataframe(drill, hide_index=True, use_container_width=True)
st.caption(
    f"Showing the latest {len(drill):,} matching rows (maximum 2,000). "
    f"Refund rows remain included in the contribution-margin calculation."
)
st.download_button(
    "Download latest matching rows (CSV)",
    data=drill.to_csv(index=False).encode("utf-8"),
    file_name="zippto_night_owl_latest_filtered.csv",
    mime="text/csv",
)

with st.expander("Metric definitions and interpretation"):
    st.markdown(
        """
        - **GMV:** sum of GMV on delivered orders, before discounts.
        - **AOV:** delivered-order GMV divided by delivered orders.
        - **Contribution margin:** net revenue on delivered/refunded rows minus rider, packaging and allocated night-store costs. Refund rows reverse revenue; they do not incur a second delivery or packaging cost.
        - **Repeat rate:** customers with at least two delivered orders divided by customers with at least one delivered order in the selected slice.
        - **On-time:** delivered orders where actual minutes are less than or equal to promised minutes, among rows with both fields present.
        - **Night Owl only:** 00:00–03:59 IST orders at night-enabled stores in the 8-week experiment window.

        The 12 official business questions and their query-backed answers are documented in reports/12_business_questions.md and sql/12_business_questions.sql.
        """
    )
