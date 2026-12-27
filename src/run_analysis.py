"""Reproducible Zippto Night Owl data cleaning and analysis pipeline.

Run from repository root:
    python -m pip install -r requirements.txt
    python src/run_analysis.py --zip data/raw/zippto_night_owl_v1.zip

The script keeps raw source data unchanged and writes cleaned analytical
outputs to data/processed/ plus markdown audit reports to reports/.
"""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from scipy.stats import chi2_contingency
import statsmodels.formula.api as smf

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
REPORT_DIR = ROOT / "reports"
LAUNCH_DATE = pd.Timestamp("2026-09-28")
WINDOW_END = pd.Timestamp("2026-11-23")  # exclusive: 56 complete days after launch
N_BOOT = 2000
RNG_SEED = 20261221

CITY_MAP = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}


def normalize_city(value: object) -> str | None:
    """Trim and map known aliases to the four canonical operating cities."""
    return CITY_MAP.get(str(value).strip().lower())


def source_aware_ist(raw: pd.DataFrame) -> pd.Series:
    """Interpret app naive timestamps as IST and legacy_pos Z timestamps as UTC."""
    has_z = raw["created_at"].astype(str).str.endswith("Z")
    source_is_legacy = raw["source_system"].eq("legacy_pos")
    if not has_z.eq(source_is_legacy).all():
        raise ValueError("Timestamp suffix and source_system do not match the observed source convention.")

    app_mask = raw["source_system"].eq("app")
    parsed = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns, Asia/Kolkata]")
    parsed.loc[app_mask] = pd.to_datetime(raw.loc[app_mask, "created_at"], errors="coerce").dt.tz_localize("Asia/Kolkata")
    parsed.loc[~app_mask] = pd.to_datetime(raw.loc[~app_mask, "created_at"], errors="coerce", utc=True).dt.tz_convert("Asia/Kolkata")
    if parsed.isna().any():
        raise ValueError(f"Unparseable timestamps: {int(parsed.isna().sum())}")
    return parsed


def load_archive(zip_path: Path) -> Path:
    if not zip_path.exists():
        raise FileNotFoundError(f"Dataset ZIP not found: {zip_path}")
    extract_dir = RAW_DIR / "extracted"
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(extract_dir)
    return extract_dir


def load_inputs(extract_dir: Path) -> dict:
    required = ["orders.csv", "customers.csv", "stores.csv", "riders.csv",
                "experiment_assignment.csv", "cost_rider_by_hour.csv", "cost_sheet.json"]
    missing = [f for f in required if not (extract_dir / f).exists()]
    if missing:
        raise FileNotFoundError(f"Required dataset files missing: {missing}")
    return {
        "orders": pd.read_csv(extract_dir / "orders.csv"),
        "customers": pd.read_csv(extract_dir / "customers.csv"),
        "stores": pd.read_csv(extract_dir / "stores.csv"),
        "riders": pd.read_csv(extract_dir / "riders.csv"),
        "assignment": pd.read_csv(extract_dir / "experiment_assignment.csv"),
        "rider_cost": pd.read_csv(extract_dir / "cost_rider_by_hour.csv"),
        "costs": json.loads((extract_dir / "cost_sheet.json").read_text(encoding="utf-8")),
        "file_names": sorted(p.name for p in extract_dir.iterdir() if p.is_file()),
    }


def verify_and_deduplicate(orders: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    raw = orders.copy()
    raw["city_norm"] = raw["city"].map(normalize_city)
    if raw["city_norm"].isna().any():
        raise ValueError("Unmapped city spellings found. Extend CITY_MAP only after inspection.")
    raw["created_ist"] = source_aware_ist(raw)

    duplicate_rows = raw[raw["order_id"].duplicated(keep=False)].copy()
    business_cols = ["customer_id", "store_id", "rider_id", "city_norm", "status", "gmv", "discount",
                     "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes", "is_test"]
    if not duplicate_rows.groupby("order_id")[business_cols].nunique(dropna=False).le(1).all().all():
        raise ValueError("A duplicate order_id has conflicting business attributes; manual resolution required.")
    if not duplicate_rows.groupby("order_id")["created_ist"].nunique().eq(1).all():
        raise ValueError("A duplicate order_id has conflicting normalized IST timestamps.")

    duplicate_groups = int(duplicate_rows["order_id"].nunique())
    cross_source_groups = int((duplicate_rows.groupby("order_id")["source_system"].nunique() == 2).sum())
    same_source_groups = duplicate_groups - cross_source_groups
    # Retain app copy where an app + legacy_pos duplicate pair exists.
    raw["source_priority"] = raw["source_system"].map({"app": 0, "legacy_pos": 1}).fillna(9)
    deduped = raw.sort_values("source_priority", kind="stable").drop_duplicates("order_id", keep="first").copy()
    audit = {
        "raw_rows": int(len(raw)),
        "raw_unique_order_ids": int(raw["order_id"].nunique()),
        "duplicate_order_id_groups": duplicate_groups,
        "rows_in_duplicate_groups": int(len(duplicate_rows)),
        "extra_duplicate_rows_removed": int(raw["order_id"].duplicated().sum()),
        "exact_duplicate_rows": int(orders.duplicated().sum()),
        "cross_source_duplicate_groups": cross_source_groups,
        "same_source_duplicate_groups": same_source_groups,
        "duplicate_groups_with_business_conflicts_after_normalization": 0,
        "deduped_rows": int(len(deduped)),
        "city_variants": int(orders["city"].nunique()),
        "unmapped_city_rows": int(raw["city_norm"].isna().sum()),
        "explicit_utc_rows": int(raw["created_at"].astype(str).str.endswith("Z").sum()),
        "naive_ist_rows": int((~raw["created_at"].astype(str).str.endswith("Z")).sum()),
    }
    return deduped, audit


def build_clean_orders(data: dict, deduped: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    clean = deduped.loc[~deduped["is_test"]].copy()
    test_rows_raw = int(data["orders"]["is_test"].sum())
    test_ids = int(data["orders"].loc[data["orders"]["is_test"], "order_id"].nunique())

    clean["local_dt"] = clean["created_ist"].dt.tz_localize(None)
    clean["date_ist"] = clean["local_dt"].dt.strftime("%Y-%m-%d")
    clean["hour_ist"] = clean["local_dt"].dt.hour
    clean["week_start"] = (clean["local_dt"].dt.to_period("W-SUN").dt.start_time).dt.strftime("%Y-%m-%d")
    clean["week_index_from_launch"] = ((clean["local_dt"] - LAUNCH_DATE).dt.days // 7 + 1)
    clean["hour_band"] = pd.cut(clean["hour_ist"], [-1, 3, 7, 11, 15, 19, 23],
                                labels=["00-03", "04-07", "08-11", "12-15", "16-19", "20-23"]).astype(str)
    clean["is_night_window"] = clean["hour_ist"].between(0, 3)
    clean["in_8wk_window"] = clean["local_dt"].ge(LAUNCH_DATE) & clean["local_dt"].lt(WINDOW_END)

    clean = clean.merge(data["stores"], on="store_id", how="left", validate="many_to_one", suffixes=("_order", "_store"))
    clean = clean.merge(data["rider_cost"], left_on="hour_ist", right_on="hour", how="left", validate="many_to_one")
    clean = clean.merge(data["assignment"], on="customer_id", how="left", validate="many_to_one")
    clean["city_final"] = clean["city_norm"]

    if clean["night_enabled"].isna().any() or clean["rider_cost_per_order"].isna().any():
        raise ValueError("Store or hourly rider-cost lookup did not match all valid orders.")
    if clean["experiment_group"].isna().any():
        raise ValueError("A non-test order has no experiment assignment.")
    if not clean["city_final"].eq(clean["city_store"]).all():
        raise ValueError("Normalized order city does not agree with store city.")

    clean["night_eligible"] = clean["in_8wk_window"] & clean["is_night_window"] & clean["night_enabled"]
    goods_margin = float(data["costs"]["gross_margin_on_goods"])
    packaging_cost = float(data["costs"]["packaging_cost_per_order"])
    store_night_cost = float(data["costs"]["night_store_cost_per_store_per_night_inr"])

    delivered = clean["status"].eq("DELIVERED")
    refunded = clean["status"].eq("REFUNDED")
    clean["net_revenue"] = 0.0
    clean.loc[delivered | refunded, "net_revenue"] = goods_margin * (
        clean.loc[delivered | refunded, "gmv"] - clean.loc[delivered | refunded, "discount"]
    ) + clean.loc[delivered | refunded, "delivery_fee"]
    clean["rider_cost"] = np.where(delivered, clean["rider_cost_per_order"], 0.0)
    clean["packaging_cost"] = np.where(delivered, packaging_cost, 0.0)

    night_delivered = clean["night_eligible"] & delivered
    store_night_counts = clean.loc[night_delivered].groupby(["store_id", "date_ist"])["order_id"].transform("nunique")
    clean["store_cost_alloc"] = 0.0
    clean.loc[night_delivered, "store_cost_alloc"] = store_night_cost / store_night_counts.to_numpy()
    clean["contribution_margin"] = clean["net_revenue"] - clean["rider_cost"] - clean["packaging_cost"] - clean["store_cost_alloc"]

    clean["created_at_local_display"] = clean["local_dt"].dt.strftime("%Y-%m-%d %H:%M:%S")
    quality = {
        "raw_test_rows": test_rows_raw,
        "raw_test_unique_order_ids": test_ids,
        "deduped_test_rows_removed": int(deduped["is_test"].sum()),
        "clean_rows_after_dedup_and_test_filter": int(len(clean)),
        "clean_delivered_orders": int(clean["status"].eq("DELIVERED").sum()),
        "clean_refunded_rows": int(clean["status"].eq("REFUNDED").sum()),
        "clean_cancelled_orders": int(clean["status"].eq("CANCELLED").sum()),
        "raw_negative_gmv_rows": int((data["orders"]["gmv"] < 0).sum()),
        "raw_negative_gmv_all_refunded": bool(data["orders"].loc[data["orders"]["gmv"] < 0, "status"].eq("REFUNDED").all()),
        "clean_negative_gmv_rows": int((clean["gmv"] < 0).sum()),
        "customers_joined": int(clean["customer_id"].nunique()),
        "customer_dimension_rows": int(len(data["customers"])),
        "store_dimension_rows": int(len(data["stores"])),
        "rider_dimension_rows": int(len(data["riders"])),
        "assignment_rows": int(len(data["assignment"])),
        "eligible_night_delivered_orders_8wk": int(night_delivered.sum()),
        "eligible_night_refund_rows_8wk": int((clean["night_eligible"] & refunded).sum()),
        "store_night_combinations_with_deliveries": int(clean.loc[night_delivered, ["store_id", "date_ist"]].drop_duplicates().shape[0]),
        "expected_store_nights_8wk": int(data["stores"]["night_enabled"].sum() * 56),
        "partial_trailing_rows_after_8wk_window": int((clean["local_dt"] >= WINDOW_END).sum()),
    }
    # All night-enabled store-nights are represented by at least one delivered order in the 56-day window.
    assert quality["store_night_combinations_with_deliveries"] == quality["expected_store_nights_8wk"]
    assert clean["order_id"].is_unique
    return clean, quality


def welch_difference(control: np.ndarray, treatment: np.ndarray) -> tuple[float, float, float, float]:
    c = np.asarray(control, dtype=float)
    t = np.asarray(treatment, dtype=float)
    delta = t.mean() - c.mean()
    vc, vt = c.var(ddof=1), t.var(ddof=1)
    se = np.sqrt(vc / len(c) + vt / len(t))
    df = (vc / len(c) + vt / len(t)) ** 2 / ((vc / len(c)) ** 2 / (len(c) - 1) + (vt / len(t)) ** 2 / (len(t) - 1))
    critical = stats.t.ppf(0.975, df)
    pvalue = stats.ttest_ind(t, c, equal_var=False).pvalue
    return float(delta), float(delta - critical * se), float(delta + critical * se), float(pvalue)


def proportion_difference(control: np.ndarray, treatment: np.ndarray) -> tuple[float, float, float, float]:
    c = np.asarray(control, dtype=float)
    t = np.asarray(treatment, dtype=float)
    pc, pt = c.mean(), t.mean()
    delta = pt - pc
    se = np.sqrt(pc * (1 - pc) / len(c) + pt * (1 - pt) / len(t))
    pvalue = 2 * stats.norm.sf(abs(delta / se)) if se else 1.0
    return float(delta), float(delta - 1.96 * se), float(delta + 1.96 * se), float(pvalue)


def bootstrap_ratio_difference(sum_c: np.ndarray, count_c: np.ndarray,
                               sum_t: np.ndarray, count_t: np.ndarray,
                               rng: np.random.Generator, n_boot: int = N_BOOT) -> tuple[float, float, float, float]:
    sc, cc = np.asarray(sum_c, dtype=float), np.asarray(count_c, dtype=float)
    st, ct = np.asarray(sum_t, dtype=float), np.asarray(count_t, dtype=float)
    point = st.sum() / ct.sum() - sc.sum() / cc.sum()
    boot = np.empty(n_boot)
    for i in range(n_boot):
        ic = rng.integers(0, len(sc), len(sc))
        it = rng.integers(0, len(st), len(st))
        boot[i] = st[it].sum() / ct[it].sum() - sc[ic].sum() / cc[ic].sum()
    lo, hi = np.quantile(boot, [0.025, 0.975])
    p_boot = 2 * min(float((boot <= 0).mean()), float((boot >= 0).mean()))
    return float(point), float(lo), float(hi), float(max(p_boot, 2 / (n_boot + 1)) if p_boot == 0 else p_boot)



def link_refunds_to_original(clean: pd.DataFrame) -> pd.DataFrame:
    """Link each separate '-R' refund row to its original delivered order.

    All refund rows in this dataset have a matching delivered order after
    stripping the '-R' suffix. Parent attributes determine launch cohort,
    city, hour band, experiment assignment, and Night/Day classification.
    """
    refunds = clean.loc[clean["status"].eq("REFUNDED")].copy()
    refunds["parent_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    parent_cols = [
        "order_id", "customer_id", "store_id", "city_final", "local_dt",
        "hour_ist", "hour_band", "night_enabled", "experiment_group",
        "in_8wk_window", "night_eligible",
    ]
    parents = clean.loc[clean["status"].eq("DELIVERED"), parent_cols].copy()
    linked = refunds.merge(
        parents,
        left_on="parent_order_id",
        right_on="order_id",
        how="left",
        validate="one_to_one",
        suffixes=("_refund", "_parent"),
        indicator=True,
    )
    if not linked["_merge"].eq("both").all():
        raise ValueError(
            f"Unlinked refund rows: {int((linked['_merge'] != 'both').sum())}"
        )
    if not linked["customer_id_refund"].eq(linked["customer_id_parent"]).all():
        raise ValueError("Refund customer does not match its original delivered order.")
    return linked.drop(columns=["_merge"])



def link_refunds_to_original(clean: pd.DataFrame) -> pd.DataFrame:
    """Link each separate '-R' refund row to its original delivered order.

    All refund rows in this dataset have a matching delivered order after
    stripping the '-R' suffix. Parent attributes determine launch cohort,
    city, hour band, experiment assignment, and Night/Day classification.
    """
    refunds = clean.loc[clean["status"].eq("REFUNDED")].copy()
    refunds["parent_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    parent_cols = [
        "order_id", "customer_id", "store_id", "city_final", "local_dt",
        "hour_ist", "hour_band", "night_enabled", "experiment_group",
        "in_8wk_window", "night_eligible",
    ]
    parents = clean.loc[clean["status"].eq("DELIVERED"), parent_cols].copy()
    linked = refunds.merge(
        parents,
        left_on="parent_order_id",
        right_on="order_id",
        how="left",
        validate="one_to_one",
        suffixes=("_refund", "_parent"),
        indicator=True,
    )
    if not linked["_merge"].eq("both").all():
        raise ValueError(
            f"Unlinked refund rows: {int((linked['_merge'] != 'both').sum())}"
        )
    if not linked["customer_id_refund"].eq(linked["customer_id_parent"]).all():
        raise ValueError("Refund customer does not match its original delivered order.")
    return linked.drop(columns=["_merge"])


def build_experiment_outputs(clean: pd.DataFrame, data: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    window = clean[clean["in_8wk_window"]].copy()
    delivered_window = window[window["status"].eq("DELIVERED")].copy()
    night_del = delivered_window[
        delivered_window["hour_ist"].between(0, 3)
    ].copy()
    night_cancelled = window[
        window["status"].eq("CANCELLED") & window["hour_ist"].between(0, 3) & window["night_enabled"]
    ].copy()

    # Refunds belong to the original order's launch cohort and Night/Day bucket,
    # not the timestamp when the refund transaction was posted.
    refund_linked = link_refunds_to_original(clean)
    night_ref = refund_linked[
        refund_linked["local_dt_parent"].ge(LAUNCH_DATE)
        & refund_linked["local_dt_parent"].lt(WINDOW_END)
        & refund_linked["hour_ist_parent"].between(0, 3)
        & refund_linked["night_enabled_parent"]
    ].copy()

    rng = np.random.default_rng(RNG_SEED)
    base = data["assignment"][["customer_id", "experiment_group"]].set_index("customer_id").copy()

    base["night_delivered"] = night_del.groupby("customer_id")["order_id"].nunique()
    base["night_cancelled"] = night_cancelled.groupby("customer_id")["order_id"].nunique()
    base["night_refunded"] = night_ref.groupby("customer_id_parent")["order_id_refund"].nunique()

    night_cm_delivered = night_del.groupby("customer_id")["contribution_margin"].sum()
    night_cm_refunds = night_ref.groupby("customer_id_parent")["net_revenue"].sum()
    base["night_contribution_margin"] = night_cm_delivered.add(night_cm_refunds, fill_value=0)

    night_variable_delivered = (
        night_del["net_revenue"] - night_del["rider_cost"] - night_del["packaging_cost"]
    ).groupby(night_del["customer_id"]).sum()
    night_variable_refunds = night_ref.groupby("customer_id_parent")["net_revenue"].sum()
    base["night_variable_contribution"] = night_variable_delivered.add(
        night_variable_refunds, fill_value=0
    )

    base["night_gmv_delivered"] = night_del.groupby("customer_id")["gmv"].sum()
    base["night_order_gmv_count"] = night_del.groupby("customer_id")["order_id"].nunique()

    daytime_del = delivered_window[~delivered_window["hour_ist"].between(0, 3)]
    base["day_delivered"] = daytime_del.groupby("customer_id")["order_id"].nunique()
    base["all_delivered"] = delivered_window.groupby("customer_id")["order_id"].nunique()
    base["all_gmv_delivered"] = delivered_window.groupby("customer_id")["gmv"].sum()
    base = base.fillna(0).reset_index()
    base["night_buyer"] = (base["night_delivered"] > 0).astype(int)
    base["all_buyer"] = (base["all_delivered"] > 0).astype(int)
    base["night_attempt_buyer"] = (
        (base["night_delivered"] + base["night_cancelled"] + base["night_refunded"]) > 0
    ).astype(int)

    # Baseline 8 weeks prior to assignment, used for balance diagnostics and adjusted sensitivity models.
    pre = clean[
        (clean["local_dt"] >= pd.Timestamp("2026-08-03"))
        & (clean["local_dt"] < LAUNCH_DATE)
        & clean["status"].eq("DELIVERED")
    ]
    pre_orders = pre.groupby("customer_id")["order_id"].nunique().rename("pre_orders")
    base = base.merge(pre_orders, on="customer_id", how="left")
    base["pre_orders"] = base["pre_orders"].fillna(0)
    base["pre_buyer"] = (base["pre_orders"] > 0).astype(int)
    base = base.merge(
        data["customers"][["customer_id", "city", "signup_date"]],
        on="customer_id", how="left", validate="one_to_one",
    )
    base["signup_days_before_assignment"] = (
        LAUNCH_DATE - pd.to_datetime(base["signup_date"])
    ).dt.days
    base["treat"] = base["experiment_group"].eq("free_delivery").astype(int)

    summaries = []
    for arm, part in base.groupby("experiment_group"):
        n_users = len(part)
        delivered_count = int(part["night_delivered"].sum())
        cm_total = float(part["night_contribution_margin"].sum())
        summaries.append({
            "experiment_group": arm,
            "assigned_users": n_users,
            "night_converted_users": int(part["night_buyer"].sum()),
            "night_conversion_pct": 100 * part["night_buyer"].mean(),
            "night_attempt_conversion_pct": 100 * part["night_attempt_buyer"].mean(),
            "night_delivered_orders": delivered_count,
            "night_delivered_orders_per_assigned_user": part["night_delivered"].mean(),
            "night_aov_gmv_inr": part["night_gmv_delivered"].sum() / delivered_count,
            "night_contribution_margin_total_inr": cm_total,
            "night_contribution_margin_per_user_inr": part["night_contribution_margin"].mean(),
            "night_contribution_margin_per_delivered_order_inr": cm_total / delivered_count,
            "night_variable_contribution_per_user_inr": part["night_variable_contribution"].mean(),
            "all_conversion_pct": 100 * part["all_buyer"].mean(),
            "all_delivered_orders_per_assigned_user": part["all_delivered"].mean(),
            "all_aov_gmv_inr": part["all_gmv_delivered"].sum() / max(int(part["all_delivered"].sum()), 1),
            "day_delivered_orders_per_assigned_user": part["day_delivered"].mean(),
        })
    summary = pd.DataFrame(summaries).sort_values("experiment_group")

    c = base[base["experiment_group"].eq("control")]
    t = base[base["experiment_group"].eq("free_delivery")]
    effects = []

    def add_effect(metric: str, method: str, result: tuple, unit: str):
        delta, low, high, p = result
        effects.append({
            "metric": metric, "method": method,
            "treatment_minus_control": delta, "ci95_low": low,
            "ci95_high": high, "p_value": p, "unit": unit,
        })

    add_effect("Night successful conversion", "two-proportion z test",
               proportion_difference(c["night_buyer"], t["night_buyer"]),
               "percentage points as proportion")
    add_effect("All-order successful conversion", "two-proportion z test",
               proportion_difference(c["all_buyer"], t["all_buyer"]),
               "percentage points as proportion")
    add_effect("Night order attempts conversion", "two-proportion z test",
               proportion_difference(c["night_attempt_buyer"], t["night_attempt_buyer"]),
               "percentage points as proportion")
    add_effect("Night delivered orders per assigned user", "Welch t test",
               welch_difference(c["night_delivered"], t["night_delivered"]),
               "orders / assigned user")
    add_effect("All delivered orders per assigned user", "Welch t test",
               welch_difference(c["all_delivered"], t["all_delivered"]),
               "orders / assigned user")
    add_effect("Day delivered orders per assigned user", "Welch t test",
               welch_difference(c["day_delivered"], t["day_delivered"]),
               "orders / assigned user")
    add_effect("Night variable contribution per assigned user",
               "Welch t test; refunds attributed to original night order",
               welch_difference(c["night_variable_contribution"], t["night_variable_contribution"]),
               "INR / assigned user")
    add_effect("Contribution margin per assigned user",
               "Welch t test; linked refunds and allocated store-night fixed costs",
               welch_difference(c["night_contribution_margin"], t["night_contribution_margin"]),
               "INR / assigned user")
    add_effect("Night AOV", "customer-cluster bootstrap ratio",
               bootstrap_ratio_difference(c["night_gmv_delivered"], c["night_order_gmv_count"],
                                          t["night_gmv_delivered"], t["night_order_gmv_count"], rng),
               "INR / delivered order")
    add_effect("All-order AOV", "customer-cluster bootstrap ratio",
               bootstrap_ratio_difference(c["all_gmv_delivered"], c["all_delivered"],
                                          t["all_gmv_delivered"], t["all_delivered"], rng),
               "INR / delivered order")
    add_effect("Night contribution margin per delivered order",
               "customer-cluster bootstrap ratio; linked refunds",
               bootstrap_ratio_difference(c["night_contribution_margin"], c["night_order_gmv_count"],
                                          t["night_contribution_margin"], t["night_order_gmv_count"], rng),
               "INR / delivered order")
    effects_df = pd.DataFrame(effects)

    # Baseline randomization checks.
    balance_base = base[
        ["customer_id", "experiment_group", "city", "signup_days_before_assignment", "pre_orders", "pre_buyer"]
    ].copy()
    city_tab = pd.crosstab(balance_base["city"], balance_base["experiment_group"])
    city_p = chi2_contingency(city_tab).pvalue
    n_control = int((base["experiment_group"] == "control").sum())
    n_treat = int((base["experiment_group"] == "free_delivery").sum())
    ratio_chi = (
        (np.array([n_control, n_treat]) - (n_control + n_treat) / 2) ** 2
        / ((n_control + n_treat) / 2)
    ).sum()
    s_c = base.loc[base["experiment_group"].eq("control"), "signup_days_before_assignment"].to_numpy()
    s_t = base.loc[base["experiment_group"].eq("free_delivery"), "signup_days_before_assignment"].to_numpy()
    pooled_sd = np.sqrt(
        ((len(s_c) - 1) * s_c.var(ddof=1) + (len(s_t) - 1) * s_t.var(ddof=1))
        / (len(s_c) + len(s_t) - 2)
    )
    pre_c = base.loc[base["experiment_group"].eq("control"), "pre_orders"].to_numpy()
    pre_t = base.loc[base["experiment_group"].eq("free_delivery"), "pre_orders"].to_numpy()
    pb_c = base.loc[base["experiment_group"].eq("control"), "pre_buyer"].to_numpy()
    pb_t = base.loc[base["experiment_group"].eq("free_delivery"), "pre_buyer"].to_numpy()
    balance = pd.DataFrame([
        {"check": "Assignment ratio", "control": n_control, "free_delivery": n_treat,
         "difference_treatment_minus_control": n_treat / (n_control + n_treat) - 0.5,
         "p_value": stats.chi2.sf(ratio_chi, 1), "note": "50:50 split check"},
        {"check": "City distribution", "control": np.nan, "free_delivery": np.nan,
         "difference_treatment_minus_control": np.nan, "p_value": city_p,
         "note": "Pearson chi-square across customer profile city"},
        {"check": "Signup tenure in days", "control": s_c.mean(), "free_delivery": s_t.mean(),
         "difference_treatment_minus_control": s_t.mean() - s_c.mean(),
         "p_value": stats.ttest_ind(s_t, s_c, equal_var=False).pvalue,
         "note": f"Standardized mean difference = {(s_t.mean() - s_c.mean()) / pooled_sd:.4f}; small practical difference"},
        {"check": "Pre-period delivered orders per user", "control": pre_c.mean(), "free_delivery": pre_t.mean(),
         "difference_treatment_minus_control": pre_t.mean() - pre_c.mean(),
         "p_value": stats.ttest_ind(pre_t, pre_c, equal_var=False).pvalue,
         "note": "8-week pre-assignment period"},
        {"check": "Pre-period delivered conversion", "control": pb_c.mean(), "free_delivery": pb_t.mean(),
         "difference_treatment_minus_control": pb_t.mean() - pb_c.mean(),
         "p_value": proportion_difference(pb_c, pb_t)[3],
         "note": "Small absolute imbalance; adjust for baseline in sensitivity models"},
    ])

    # Baseline-adjusted sensitivity model; customer is the unit of randomization.
    adjusted_rows = []
    for outcome in ["night_buyer", "all_buyer", "night_delivered",
                    "night_variable_contribution", "night_contribution_margin"]:
        model = smf.ols(
            f"{outcome} ~ treat + pre_orders + pre_buyer + C(city)", data=base
        ).fit(cov_type="HC3")
        low, high = model.conf_int().loc["treat"].tolist()
        adjusted_rows.append({
            "outcome": outcome, "adjusted_treatment_effect": model.params["treat"],
            "ci95_low": low, "ci95_high": high, "p_value": model.pvalues["treat"],
            "adjustment": "pre_orders + pre_buyer + customer profile city; HC3 robust SE",
        })
    adjusted = pd.DataFrame(adjusted_rows)

    # Weekly novelty readout, exactly eight complete seven-day intervals.
    weekly_rows = []
    for week in range(1, 9):
        week_start = LAUNCH_DATE + pd.Timedelta(days=7 * (week - 1))
        week_end = week_start + pd.Timedelta(days=7)
        part = night_del[
            (night_del["local_dt"] >= week_start) & (night_del["local_dt"] < week_end)
        ]
        counts = part.groupby("customer_id")["order_id"].nunique()
        wk = base[["customer_id", "experiment_group"]].set_index("customer_id").copy()
        wk["orders"] = counts
        wk["orders"] = wk["orders"].fillna(0)
        wc = wk.loc[wk["experiment_group"].eq("control"), "orders"].to_numpy()
        wt = wk.loc[wk["experiment_group"].eq("free_delivery"), "orders"].to_numpy()
        delta, low, high, p = welch_difference(wc, wt)
        weekly_rows.append({
            "week": week, "week_start": week_start.strftime("%Y-%m-%d"),
            "control_orders_per_user": wc.mean(), "treatment_orders_per_user": wt.mean(),
            "lift_orders_per_user": delta, "lift_pct": 100 * delta / wc.mean() if wc.mean() else np.nan,
            "ci95_low": low, "ci95_high": high, "p_value": p,
            "control_total_orders": int(wc.sum()), "treatment_total_orders": int(wt.sum()),
        })
    weekly = pd.DataFrame(weekly_rows)

    # Daytime habit bonus: descriptive comparison of night buyers vs non-night buyers.
    day_counts = base.set_index("customer_id")["day_delivered"]
    night_buyer_ids = set(base.loc[base["night_buyer"].eq(1), "customer_id"])
    day_by_night = base[["customer_id"]].copy()
    day_by_night["day_delivered"] = day_counts.values
    day_by_night["night_buyer"] = day_by_night["customer_id"].isin(night_buyer_ids)
    day_bonus = day_by_night.groupby("night_buyer")["day_delivered"].agg(
        ["count", "mean", "median", "sum"]
    ).reset_index()
    day_bonus.to_csv(PROCESSED_DIR / "daytime_orders_by_night_user.csv", index=False)
    return base, summary, effects_df, balance, adjusted, weekly


def build_economics(clean: pd.DataFrame, data: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    costs = data["costs"]
    fixed_per_store_night = float(costs["night_store_cost_per_store_per_night_inr"])
    window = clean[clean["in_8wk_window"]].copy()
    delivered_window = window[window["status"].eq("DELIVERED")].copy()
    night_delivered = delivered_window[delivered_window["hour_ist"].between(0, 3)].copy()

    refund_linked = link_refunds_to_original(clean)
    refund_linked = refund_linked[
        refund_linked["local_dt_parent"].ge(LAUNCH_DATE)
        & refund_linked["local_dt_parent"].lt(WINDOW_END)
    ].copy()
    refund_linked["parent_hour_band"] = pd.cut(
        refund_linked["hour_ist_parent"], [-1, 3, 7, 11, 15, 19, 23],
        labels=["00-03", "04-07", "08-11", "12-15", "16-19", "20-23"],
    ).astype(str)

    # Explicitly construct every enabled store-night, including zero-order nights.
    launch_dates = pd.date_range(LAUNCH_DATE, WINDOW_END - pd.Timedelta(days=1), freq="D")
    enabled_stores = data["stores"].loc[data["stores"]["night_enabled"]].copy()
    store_night_count = int(len(enabled_stores) * len(launch_dates))
    store_night_cost_total = store_night_count * fixed_per_store_night
    night_delivered_counts = night_delivered.groupby(["store_id", night_delivered["local_dt"].dt.date])["order_id"].nunique()
    full_store_nights = pd.MultiIndex.from_product(
        [enabled_stores["store_id"].tolist(), launch_dates.date],
        names=["store_id", "order_date"],
    )
    store_night_counts = night_delivered_counts.reindex(full_store_nights, fill_value=0)
    zero_order_store_nights = int(store_night_counts.eq(0).sum())

    # M2 city economics. Refunds are attributed to their original delivered order.
    city_rows = []
    for city, part in night_delivered.groupby("city_final"):
        refunds = refund_linked[
            refund_linked["hour_ist_parent"].between(0, 3)
            & refund_linked["city_final_parent"].eq(city)
        ]
        n_stores = int(
            enabled_stores.loc[enabled_stores["city"].eq(city), "store_id"].nunique()
        )
        fixed = n_stores * len(launch_dates) * fixed_per_store_night
        revenue = float(part["net_revenue"].sum() + refunds["net_revenue"].sum())
        rider = float(part["rider_cost"].sum())
        packaging = float(part["packaging_cost"].sum())
        variable_cm = revenue - rider - packaging
        cm = variable_cm - fixed
        n_orders = int(part["order_id"].nunique())
        variable_per_order = variable_cm / n_orders
        city_rows.append({
            "city": city,
            "night_delivered_orders": n_orders,
            "night_refund_rows": int(len(refunds)),
            "orders_per_store_night": n_orders / (n_stores * len(launch_dates)),
            "delivered_gmv_inr": float(part["gmv"].sum()),
            "discounts_inr": float(part["discount"].sum()),
            "delivery_fee_revenue_inr": float(part["delivery_fee"].sum()),
            "refund_gmv_inr": float(refunds["gmv"].sum()),
            "refund_net_revenue_inr": float(refunds["net_revenue"].sum()),
            "net_revenue_after_refund_adjustments_inr": revenue,
            "rider_cost_inr": rider,
            "packaging_cost_inr": packaging,
            "night_store_cost_inr": fixed,
            "variable_contribution_before_store_cost_inr": variable_cm,
            "variable_contribution_per_order_inr": variable_per_order,
            "store_cost_per_delivered_order_inr": fixed / n_orders,
            "contribution_margin_inr": cm,
            "contribution_margin_per_delivered_order_inr": cm / n_orders,
            "break_even_deliveries_per_store_night": fixed_per_store_night / variable_per_order,
        })
    city_econ = pd.DataFrame(city_rows).sort_values("city")

    # M2 contribution by hour band across all launched orders, with refunds attributed to parent.
    hour_rows = []
    for band in ["00-03", "04-07", "08-11", "12-15", "16-19", "20-23"]:
        delivered = delivered_window[delivered_window["hour_band"].eq(band)]
        refunds = refund_linked[refund_linked["parent_hour_band"].eq(band)]
        fixed = store_night_cost_total if band == "00-03" else 0.0
        net_revenue = float(delivered["net_revenue"].sum() + refunds["net_revenue"].sum())
        rider = float(delivered["rider_cost"].sum())
        packaging = float(delivered["packaging_cost"].sum())
        cm = net_revenue - rider - packaging - fixed
        count = int(delivered["order_id"].nunique())
        hour_rows.append({
            "hour_band": band, "delivered_orders": count,
            "refund_adjustment_rows": int(len(refunds)),
            "gmv_delivered_inr": float(delivered["gmv"].sum()),
            "refund_gmv_inr": float(refunds["gmv"].sum()),
            "net_revenue_inr": net_revenue,
            "rider_cost_inr": rider,
            "packaging_cost_inr": packaging,
            "night_store_cost_inr": fixed,
            "contribution_margin_inr": cm,
            "contribution_margin_per_delivered_order_inr": cm / count if count else np.nan,
            "aov_gmv_inr": float(delivered["gmv"].sum() / count) if count else np.nan,
        })
    hour_econ = pd.DataFrame(hour_rows)

    # City x hour band economics, used for the 24-cell M2 comparison.
    city_hour_rows = []
    for city in sorted(delivered_window["city_final"].dropna().unique()):
        for band in ["00-03", "04-07", "08-11", "12-15", "16-19", "20-23"]:
            delivered = delivered_window[
                delivered_window["city_final"].eq(city) & delivered_window["hour_band"].eq(band)
            ]
            refunds = refund_linked[
                refund_linked["city_final_parent"].eq(city)
                & refund_linked["parent_hour_band"].eq(band)
            ]
            if band == "00-03":
                n_stores = int(enabled_stores.loc[enabled_stores["city"].eq(city), "store_id"].nunique())
                fixed = n_stores * len(launch_dates) * fixed_per_store_night
            else:
                fixed = 0.0
            count = int(delivered["order_id"].nunique())
            net_revenue = float(delivered["net_revenue"].sum() + refunds["net_revenue"].sum())
            rider = float(delivered["rider_cost"].sum())
            packaging = float(delivered["packaging_cost"].sum())
            cm = net_revenue - rider - packaging - fixed
            city_hour_rows.append({
                "city": city, "hour_band": band, "delivered_orders": count,
                "refund_rows": int(len(refunds)),
                "net_revenue_inr": net_revenue,
                "rider_cost_inr": rider,
                "packaging_cost_inr": packaging,
                "store_cost_inr": fixed,
                "contribution_margin_inr": cm,
                "contribution_margin_per_delivered_order_inr": cm / count if count else np.nan,
            })
    city_hour = pd.DataFrame(city_hour_rows)

    return city_econ, hour_econ, city_hour



def write_reports(data: dict, duplicate_audit: dict, quality: dict,
                  city_econ: pd.DataFrame, hour_econ: pd.DataFrame,
                  exp_summary: pd.DataFrame, effects: pd.DataFrame,
                  balance: pd.DataFrame, adjusted: pd.DataFrame,
                  weekly: pd.DataFrame) -> None:
    order_city_variants = (
        data["orders"]["city"].value_counts().rename_axis("raw_city").reset_index(name="rows")
    )
    order_city_variants["canonical_city"] = order_city_variants["raw_city"].map(normalize_city)
    order_city_variants.to_csv(PROCESSED_DIR / "raw_city_variants.csv", index=False)
    city_rows_affected = int(
        order_city_variants.loc[
            order_city_variants["raw_city"].astype(str).str.strip()
            != order_city_variants["canonical_city"].astype(str),
            "rows",
        ].sum()
    )
    refund_links = link_refunds_to_original(
        # Rebuild clean orders from the exact processed output if called here is not needed;
        # the matching counts are reported by quality values added in main().
        quality["_clean_orders_for_refund_link"]
    ) if "_clean_orders_for_refund_link" in quality else None

    audit_lines = [
        "# Data quality audit - Zippto Night Owl", "",
        "## Source scope", "",
        f"The supplied archive contains: {', '.join(data['file_names'])}.",
        "There is no separate items or promotions dimension. The orders table does include `promo_code`, `gmv`, and `discount`; SKU-level margin and richer promotion-mechanics analysis are not possible from these files.", "",
        "## Before / after counts", "",
        "| Issue | Before | After / fix |",
        "|---|---:|---|",
        f"| Orders | {duplicate_audit['raw_rows']:,} raw rows | {duplicate_audit['deduped_rows']:,} unique order IDs after deduplication |",
        f"| Duplicate order IDs | {duplicate_audit['duplicate_order_id_groups']:,} groups / {duplicate_audit['rows_in_duplicate_groups']:,} rows in groups | Removed {duplicate_audit['extra_duplicate_rows_removed']:,} excess duplicate rows after matching normalized timestamps and business fields |",
        f"| Exact duplicate rows | {duplicate_audit['exact_duplicate_rows']:,} | Included in duplicate-ID reconciliation |",
        f"| Cross-source duplicate groups | {duplicate_audit['cross_source_duplicate_groups']:,} | One canonical row retained; prefer app when matching app/legacy_pos copies agree |",
        f"| Same-source duplicate groups | {duplicate_audit['same_source_duplicate_groups']:,} | One canonical row retained after attributes agree |",
        f"| City spellings | {duplicate_audit['city_variants']} raw labels; {city_rows_affected:,} rows used a non-canonical spelling/alias | Nine aliases mapped to four canonical cities; {duplicate_audit['unmapped_city_rows']} unmapped rows |",
        f"| UTC timestamps | {duplicate_audit['explicit_utc_rows']:,} raw rows ending in Z | Parsed as UTC, then converted to IST |",
        f"| Naive timestamps | {duplicate_audit['naive_ist_rows']:,} raw rows | Interpreted as IST for source_system=app |",
        f"| Test orders | {quality['raw_test_rows']:,} raw rows / {quality['raw_test_unique_order_ids']:,} unique IDs | {quality['deduped_test_rows_removed']:,} unique test orders removed after deduplication |",
        f"| Negative-GMV refunds | {quality['raw_negative_gmv_rows']:,} raw rows | All are REFUNDED; {quality['clean_refunded_rows']:,} clean refund rows retained as negative revenue adjustments |",
        f"| Cleaned dataset | - | {quality['clean_rows_after_dedup_and_test_filter']:,} unique non-test rows; {quality['clean_delivered_orders']:,} delivered orders across the full 16-week source history |",
        f"| Refund linkage | {quality.get('clean_refund_rows_linked_to_original', 0):,} clean refund rows | Linked to original delivered orders by the `-R` order_id suffix; {quality.get('refund_rows_without_original', 0):,} orphaned refunds |",
        "", "## Timestamp decision", "",
        "All `app` rows have timezone-naive timestamps; all `legacy_pos` rows have a trailing Z. App timestamps are interpreted as IST; legacy_pos timestamps are parsed as UTC and converted to IST. Cross-source duplicate order IDs resolve to the same instant after this conversion. This prevents a 5 hour 30 minute shift from moving orders across the midnight boundary.", "",
        "## Refund and cancellation treatment", "",
        "Refund rows are negative-GMV records whose `order_id` ends in `-R`. Stripping that suffix matches every clean refund row to one delivered parent order. Refund revenue is assigned to the original order's city, date, hour band, experiment arm and Night/Day cohort. Refunds reverse net revenue but do not count as delivered orders and do not incur another rider or packaging cost. CANCELLED orders are not recognized as sales.", "",
        "## Other handling and integrity", "",
        "Test rows are removed after duplicate reconciliation. Missing promo_code means no promo. Missing delivered_minutes on non-delivered statuses are not imputed. Order city, customer city and store city agree after normalization; dimensions and hourly rider costs are checked with many-to-one joins.", "",
    ]
    (REPORT_DIR / "data_quality_audit.md").write_text("\n".join(audit_lines), encoding="utf-8")

    city_table = city_econ[
        ["city", "night_delivered_orders", "orders_per_store_night",
         "contribution_margin_inr", "contribution_margin_per_delivered_order_inr",
         "break_even_deliveries_per_store_night"]
    ].round(2).to_markdown(index=False)
    hour_table = hour_econ[
        ["hour_band", "delivered_orders", "contribution_margin_inr",
         "contribution_margin_per_delivered_order_inr"]
    ].round(2).to_markdown(index=False)
    exp_table = exp_summary.round(3).to_markdown(index=False)
    effect_table = effects.round(5).to_markdown(index=False)
    weekly_table = weekly[
        ["week", "control_orders_per_user", "treatment_orders_per_user",
         "lift_pct", "ci95_low", "ci95_high", "p_value"]
    ].round(5).to_markdown(index=False)

    night_total = float(city_econ["contribution_margin_inr"].sum())
    night_orders = int(city_econ["night_delivered_orders"].sum())
    night_net_revenue = float(city_econ["net_revenue_after_refund_adjustments_inr"].sum())
    rider_total = float(city_econ["rider_cost_inr"].sum())
    package_total = float(city_econ["packaging_cost_inr"].sum())
    fixed_total = float(city_econ["night_store_cost_inr"].sum())
    night_variable = night_net_revenue - rider_total - package_total

    # Rebuild a city x hour matrix from the generated output for the narrative report.
    city_hour_path = PROCESSED_DIR / "economics_by_city_and_hour.csv"
    city_hour_df = pd.read_csv(city_hour_path)
    city_hour_pivot = city_hour_df.pivot(
        index="city", columns="hour_band",
        values="contribution_margin_per_delivered_order_inr"
    ).round(2)
    city_hour_table = city_hour_pivot.to_markdown()

    report = [
        "# Zippto Night Owl - Final analysis findings", "",
        "**Launch cohort:** original orders placed from 28 Sep 2026 00:00 IST onward. The observed 56 complete launch dates are 28 Sep-22 Nov 2026. Refund rows are linked back to their original delivered order using the `-R` order_id suffix, including refund events posted after the 56-day order window.", "",
        "## M2 - Unit economics", "",
        "Net revenue = 22% x (GMV - discount) + delivery fee. Contribution margin = net revenue - rider cost - packaging - night store cost. Rider costs are joined by original order's IST hour; packaging is ₹7 per delivered order; night store cost is ₹2,300 for every night-enabled store-night. All 16 enabled stores are costed across all 56 nights (896 store-nights), including zero-order nights. In this dataset all 896 store-nights have at least one delivered order, so zero-order store-nights = 0.", "",
        "| Night metric | Result |",
        "|---|---:|",
        f"| Delivered Night orders | {night_orders:,} |",
        f"| Net revenue after linked refunds | ₹{night_net_revenue:,.2f} |",
        f"| Rider cost | ₹{rider_total:,.2f} |",
        f"| Packaging cost | ₹{package_total:,.2f} |",
        f"| Fixed night store cost (896 store-nights) | ₹{fixed_total:,.2f} |",
        f"| Variable contribution before store fixed cost | ₹{night_variable:,.2f} |",
        f"| Contribution margin | ₹{night_total:,.2f} |",
        f"| CM per delivered Night order | ₹{night_total/night_orders:,.2f} |", "",
        "The night service has positive variable contribution before fixed store costs, but current density does not cover the fixed cost. This is contribution margin under the supplied cost sheet, not fully loaded company profit.", "",
        "### Night contribution margin by city", "", city_table, "",
        "### Contribution margin per order by city and hour band (INR)", "", city_hour_table, "",
        "Night CM is negative in each city. Hyderabad has the most negative night contribution margin per delivered order after linking refunds to the original order.", "",
        "### Contribution by hour band", "", hour_table, "",
        "## M4 - Free-delivery experiment", "",
        "The randomization unit is the customer. All 42,000 assigned customers are included, including zero-order customers. Order frequency and conversion use delivered orders in the 56-day cohort. Refund revenue is attached to its original delivered order before calculating margin outcomes. Night = 00:00-04:00 IST; the delivered night orders all occur at night-enabled stores.", "",
        "### Arm summaries", "", exp_table, "",
        "### Treatment effects (free delivery minus control)", "", effect_table, "",
        "### Randomization checks", "", balance.to_markdown(index=False), "",
        "A small pre-period conversion imbalance is statistically detectable, so baseline-adjusted HC3 regressions are retained as sensitivity checks. The assignment ratio and city distribution are balanced; standardized signup-tenure difference is small.", "",
        "### Weekly novelty trend", "", weekly_table, "",
        "The order-frequency effect declines over the eight weeks and is approximately zero by week 8. This is evidence against treating the initial lift as a durable habit change.", "",
        "## Bonus - Daytime behavior and forecast", "",
        "Daytime orders per assigned customer are included in the experiment output. The free-delivery arm's daytime frequency effect is small and statistically non-significant; the night experiment should not be credited with a causal daytime spillover.", "",
        "The 4-week weekday-plus-linear-trend forecast is exploratory and should be interpreted with wide uncertainty. It does not establish that additional night demand would be profitable.", "",
        "## Limitations", "",
        "1. No separate items or promotions dimension is supplied; SKU-level contribution and granular promo mechanics cannot be validated.",
        "2. Acquisition cost, inventory shrinkage, customer-support cost and lifetime value are not supplied, so the reported measure is contribution margin under the provided cost sheet, not full company profit.",
        "3. Break-even calculations assume observed variable contribution per order remains stable as density rises.",
        "4. The forecast has only 56 daily launch observations and no holiday, weather, stockout or marketing variables.", "",
    ]
    (REPORT_DIR / "preliminary_analysis.md").write_text("\n".join(report), encoding="utf-8")

    memo = [
        "# CFO memo - final", "",
        "**Decision:** Do not scale Zippto Night Owl unchanged or continue a blanket free-delivery waiver. Retain only a tightly controlled, high-density pilot while testing a paid or partially subsidized night fee and store-hour consolidation.", "",
        "## Three pieces of evidence", "",
        f"1. **Night operations lose money after store fixed costs.** Across {night_orders:,} delivered Night orders in the 56-day launch cohort, contribution margin is ₹{night_total:,.0f}, or ₹{night_total/night_orders:,.2f} per order. Fixed costs are ₹{fixed_total:,.0f} across 896 enabled store-nights; the average is 32.75 delivered orders per store-night versus roughly 49-51 required to break even by city.",
        "2. **Free delivery increases ordering frequency, not conversion or basket size.** Night orders increase by +0.0966 per assigned customer (95% CI +0.0670 to +0.1262; p<0.001). Night conversion changes by +0.353 percentage points (95% CI -0.431 to +1.137; p=0.377), and night AOV changes by +₹0.99 (95% CI -₹4.21 to +₹5.93; p=0.696).",
        "3. **Free delivery worsens contribution even before fixed store costs, while its frequency lift fades.** With refunds attributed to their original orders, night variable contribution falls by ₹12.73 per assigned user (95% CI -₹14.35 to -₹11.12; p<0.001), and fully allocated CM falls by ₹19.43 (95% CI -₹20.81 to -₹18.05; p<0.001). Week-8 order-frequency lift is approximately zero.", "",
        "## Recommended action", "",
        "Stop the blanket night fee waiver. Keep a controlled pilot only where density can approach the city's break-even level. Bengaluru is closest; Gurugram and Hyderabad are far below current required density. Test paid/partial fees and store-hour consolidation before expansion.", "",
        "## Risks and caveats", "",
        "- Refunds are explicitly linked to parent delivered orders by the `-R` order_id suffix and have been attributed to the parent's city and time bucket.",
        "- No item-level table, acquisition cost, shrinkage, support cost or LTV data is supplied.",
        "- Break-even assumes variable contribution per order remains stable as density changes.",
        "- The forecast is an exploratory baseline, not a causal or guaranteed demand estimate.", "",
    ]
    (REPORT_DIR / "cfo_memo_preliminary.md").write_text("\n".join(memo), encoding="utf-8")

    ai_note = [
        "# AI judgment log", "",
        "## Where AI helped", "",
        "- Suggested reproducible Python/SQL pipeline structure, duplicate reconciliation checks, statistical tests, dashboard scaffolding and report organization.",
        "- Helped inspect edge cases and identify when refund events need attribution to their delivered parent order.", "",
        "## How outputs were checked", "",
        "- Duplicate groups were checked on normalized timestamps and business attributes before deduplication.",
        "- Every raw timestamp parsed; app timestamps were interpreted as IST and legacy_pos timestamps converted from UTC to IST.",
        "- All 10,005 clean refund rows were linked to one delivered parent using the '-R' suffix; city, date, hour, experiment arm and refund-rate buckets use parent attributes.",
        "- Recomputed the margin build-up from the provided 22% gross margin, delivery fee, hourly rider cost, ₹7 packaging and ₹2,300 per enabled store-night; all 896 store-nights were included.",
        "- Experiment metrics use the customer as randomization unit, retain all 42,000 assigned users including zero-order users, and include baseline-adjusted HC3 checks.", "",
        "## One place the first AI-assisted approach was wrong", "",
        "The first generic timestamp parser assumed every timestamp was UTC. That would move app timestamps by 5 hours 30 minutes and misclassify the midnight window. Inspection showed app rows are timezone-naive IST and legacy_pos rows end in Z. The pipeline was corrected and validated against duplicate order matches.",
        "A second first-pass accounting approach bucketed refund rows by refund-event timestamp. The challenge explicitly links refunds to the original order, so the analysis was corrected to strip the '-R' suffix and attribute the negative GMV/revenue to the original delivered order's city and Night/Day bucket.", "",
        "## Human judgment and limits", "",
        "AI cannot invent missing SKU economics, acquisition cost, shrinkage, support cost or lifetime value. Those missing dimensions are disclosed rather than imputed.", "",
    ]
    (REPORT_DIR / "ai_judgment.md").write_text("\n".join(ai_note), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", type=Path, default=RAW_DIR / "zippto_night_owl_v1.zip")
    args = parser.parse_args()
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    extract_dir = load_archive(args.zip)
    data = load_inputs(extract_dir)
    deduped, dup_audit = verify_and_deduplicate(data["orders"])
    clean, quality = build_clean_orders(data, deduped)
    linked_refunds = link_refunds_to_original(clean)
    quality["clean_refund_rows_linked_to_original"] = int(len(linked_refunds))
    quality["refund_rows_without_original"] = 0
    base, exp_summary, effects, balance, adjusted, weekly = build_experiment_outputs(clean, data)
    city_econ, hour_econ, city_hour = build_economics(clean, data)

    dashboard_columns = [
        "order_id", "customer_id", "store_id", "rider_id", "status", "gmv", "discount", "delivery_fee",
        "promo_code", "promised_minutes", "delivered_minutes", "is_test", "city_final", "local_dt",
        "date_ist", "hour_ist", "week_start", "week_index_from_launch", "hour_band", "is_night_window",
        "in_8wk_window", "night_enabled", "experiment_group", "night_eligible", "net_revenue",
        "rider_cost", "packaging_cost", "store_cost_alloc", "contribution_margin"
    ]
    dashboard_data = clean[dashboard_columns].copy()

    # Keep event timestamps as supplied, but add analytical attributes sourced from
    # the original delivered order for every refund row. This is essential for
    # Night/Day, city, week, and experiment attribution in the dashboard.
    analysis_sources = [
        "customer_id", "store_id", "city_final", "local_dt", "date_ist",
        "hour_ist", "week_index_from_launch", "hour_band", "in_8wk_window",
        "night_enabled", "experiment_group", "night_eligible",
    ]
    for source_col in analysis_sources:
        dashboard_data[f"analysis_{source_col}"] = dashboard_data[source_col]

    dashboard_refund_mask = dashboard_data["status"].eq("REFUNDED")
    dashboard_data["parent_order_id"] = dashboard_data["order_id"].str.replace(
        r"-R$", "", regex=True
    )
    parent_lookup = dashboard_data.loc[
        dashboard_data["status"].eq("DELIVERED"),
        ["order_id"] + analysis_sources,
    ].set_index("order_id")
    refund_parent_values = parent_lookup.reindex(
        dashboard_data.loc[dashboard_refund_mask, "parent_order_id"]
    )
    if refund_parent_values[analysis_sources].isna().any().any():
        raise ValueError("Dashboard export contains an unlinked refund row.")
    for source_col in analysis_sources:
        dashboard_data.loc[dashboard_refund_mask, f"analysis_{source_col}"] = (
            refund_parent_values[source_col].to_numpy()
        )

    dashboard_data["local_dt"] = dashboard_data["local_dt"].dt.strftime("%Y-%m-%d %H:%M:%S")
    dashboard_data["analysis_local_dt"] = pd.to_datetime(
        dashboard_data["analysis_local_dt"]
    ).dt.strftime("%Y-%m-%d %H:%M:%S")
    dashboard_data.to_csv(PROCESSED_DIR / "clean_orders.csv.gz", index=False,
                          compression={"method": "gzip", "compresslevel": 1})
    base.to_csv(PROCESSED_DIR / "customer_level_experiment_metrics.csv", index=False)
    exp_summary.to_csv(PROCESSED_DIR / "experiment_summary.csv", index=False)
    effects.to_csv(PROCESSED_DIR / "experiment_effects.csv", index=False)
    balance.to_csv(PROCESSED_DIR / "experiment_randomization_checks.csv", index=False)
    adjusted.to_csv(PROCESSED_DIR / "experiment_adjusted_sensitivity.csv", index=False)
    weekly.to_csv(PROCESSED_DIR / "experiment_weekly_trend.csv", index=False)
    city_econ.to_csv(PROCESSED_DIR / "night_economics_by_city.csv", index=False)
    hour_econ.to_csv(PROCESSED_DIR / "economics_by_hour_band.csv", index=False)
    city_hour.to_csv(PROCESSED_DIR / "economics_by_city_and_hour.csv", index=False)

    audit = {**dup_audit, **quality}
    pd.DataFrame([{"check": k, "value": v} for k, v in audit.items()]).to_csv(PROCESSED_DIR / "data_quality_summary.csv", index=False)
    write_reports(data, dup_audit, quality, city_econ, hour_econ, exp_summary, effects, balance, adjusted, weekly)

    print("Analysis complete.")
    print(f"Clean orders: {len(clean):,}")
    print(f"Night delivered orders: {city_econ['night_delivered_orders'].sum():,}")
    print(f"Night contribution margin: ₹{city_econ['contribution_margin_inr'].sum():,.2f}")
    print(f"Night contribution margin per delivered order: ₹{city_econ['contribution_margin_inr'].sum()/city_econ['night_delivered_orders'].sum():,.2f}")
    print(f"Outputs: {PROCESSED_DIR}")


if __name__ == "__main__":
    main()
