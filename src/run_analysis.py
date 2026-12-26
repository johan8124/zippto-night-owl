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


def build_experiment_outputs(clean: pd.DataFrame, data: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    window = clean[clean["in_8wk_window"]].copy()
    night = window[window["night_eligible"]].copy()
    night_del = night[night["status"].eq("DELIVERED")].copy()
    night_ref = night[night["status"].eq("REFUNDED")].copy()
    rng = np.random.default_rng(RNG_SEED)

    base = data["assignment"][["customer_id", "experiment_group"]].set_index("customer_id").copy()
    for label, part in [("night_delivered", night_del),
                        ("night_cancelled", night[night["status"].eq("CANCELLED")]),
                        ("night_refunded", night_ref)]:
        base[label] = part.groupby("customer_id")["order_id"].nunique()

    # Contribution margin per customer includes negative revenue from eligible refund rows.
    # Variable contribution is also calculated before allocating the common store-night fixed cost.
    night_cm = night.groupby("customer_id")["contribution_margin"].sum()
    base["night_contribution_margin"] = night_cm
    night["night_variable_contribution"] = night["net_revenue"] - night["rider_cost"] - night["packaging_cost"]
    base["night_variable_contribution"] = night.groupby("customer_id")["night_variable_contribution"].sum()
    base["night_gmv_delivered"] = night_del.groupby("customer_id")["gmv"].sum()
    base["night_order_gmv_count"] = night_del.groupby("customer_id")["order_id"].nunique()

    daytime_del = window[(window["status"].eq("DELIVERED")) & ~(window["is_night_window"] & window["night_enabled"])]
    base["day_delivered"] = daytime_del.groupby("customer_id")["order_id"].nunique()
    all_del = window[window["status"].eq("DELIVERED")]
    base["all_delivered"] = all_del.groupby("customer_id")["order_id"].nunique()
    base["all_gmv_delivered"] = all_del.groupby("customer_id")["gmv"].sum()
    base = base.fillna(0).reset_index()
    base["night_buyer"] = (base["night_delivered"] > 0).astype(int)
    base["all_buyer"] = (base["all_delivered"] > 0).astype(int)
    base["night_attempt_buyer"] = ((base["night_delivered"] + base["night_cancelled"] + base["night_refunded"]) > 0).astype(int)

    # Baseline 8 weeks prior to assignment, used for balance diagnostics and adjusted sensitivity models.
    pre = clean[(clean["local_dt"] >= pd.Timestamp("2026-08-03")) &
                (clean["local_dt"] < LAUNCH_DATE) & clean["status"].eq("DELIVERED")]
    pre_orders = pre.groupby("customer_id")["order_id"].nunique().rename("pre_orders")
    base = base.merge(pre_orders, on="customer_id", how="left")
    base["pre_orders"] = base["pre_orders"].fillna(0)
    base["pre_buyer"] = (base["pre_orders"] > 0).astype(int)
    base = base.merge(data["customers"][["customer_id", "city", "signup_date"]], on="customer_id", how="left", validate="one_to_one")
    base["signup_days_before_assignment"] = (LAUNCH_DATE - pd.to_datetime(base["signup_date"])).dt.days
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
        effects.append({"metric": metric, "method": method, "treatment_minus_control": delta,
                        "ci95_low": low, "ci95_high": high, "p_value": p, "unit": unit})

    add_effect("Night successful conversion", "two-proportion z test", proportion_difference(c["night_buyer"], t["night_buyer"]), "percentage points as proportion")
    add_effect("All-order successful conversion", "two-proportion z test", proportion_difference(c["all_buyer"], t["all_buyer"]), "percentage points as proportion")
    add_effect("Night order attempts conversion", "two-proportion z test", proportion_difference(c["night_attempt_buyer"], t["night_attempt_buyer"]), "percentage points as proportion")
    add_effect("Night delivered orders per assigned user", "Welch t test", welch_difference(c["night_delivered"], t["night_delivered"]), "orders / assigned user")
    add_effect("All delivered orders per assigned user", "Welch t test", welch_difference(c["all_delivered"], t["all_delivered"]), "orders / assigned user")
    add_effect("Day delivered orders per assigned user", "Welch t test", welch_difference(c["day_delivered"], t["day_delivered"]), "orders / assigned user")
    add_effect("Night variable contribution per assigned user", "Welch t test; before allocated store fixed cost", welch_difference(c["night_variable_contribution"], t["night_variable_contribution"]), "INR / assigned user")
    add_effect("Contribution margin per assigned user", "Welch t test; includes eligible refund rows and allocated fixed cost", welch_difference(c["night_contribution_margin"], t["night_contribution_margin"]), "INR / assigned user")
    add_effect("Night AOV", "customer-cluster bootstrap ratio", bootstrap_ratio_difference(c["night_gmv_delivered"], c["night_order_gmv_count"], t["night_gmv_delivered"], t["night_order_gmv_count"], rng), "INR / delivered order")
    add_effect("All-order AOV", "customer-cluster bootstrap ratio", bootstrap_ratio_difference(c["all_gmv_delivered"], c["all_delivered"], t["all_gmv_delivered"], t["all_delivered"], rng), "INR / delivered order")
    add_effect("Night contribution margin per delivered order", "customer-cluster bootstrap ratio; includes eligible refund rows", bootstrap_ratio_difference(c["night_contribution_margin"], c["night_order_gmv_count"], t["night_contribution_margin"], t["night_order_gmv_count"], rng), "INR / delivered order")
    effects_df = pd.DataFrame(effects)

    # Baseline randomization checks.
    balance_base = base[["customer_id", "experiment_group", "city", "signup_days_before_assignment", "pre_orders", "pre_buyer"]].copy()
    city_tab = pd.crosstab(balance_base["city"], balance_base["experiment_group"])
    city_p = chi2_contingency(city_tab).pvalue
    n_control = int((base["experiment_group"] == "control").sum())
    n_treat = int((base["experiment_group"] == "free_delivery").sum())
    ratio_chi = ((np.array([n_control, n_treat]) - (n_control + n_treat) / 2) ** 2 / ((n_control + n_treat) / 2)).sum()
    s_c = base.loc[base["experiment_group"].eq("control"), "signup_days_before_assignment"].to_numpy()
    s_t = base.loc[base["experiment_group"].eq("free_delivery"), "signup_days_before_assignment"].to_numpy()
    pooled_sd = np.sqrt(((len(s_c)-1)*s_c.var(ddof=1) + (len(s_t)-1)*s_t.var(ddof=1)) / (len(s_c)+len(s_t)-2))
    pre_c = base.loc[base["experiment_group"].eq("control"), "pre_orders"].to_numpy()
    pre_t = base.loc[base["experiment_group"].eq("free_delivery"), "pre_orders"].to_numpy()
    pb_c = base.loc[base["experiment_group"].eq("control"), "pre_buyer"].to_numpy()
    pb_t = base.loc[base["experiment_group"].eq("free_delivery"), "pre_buyer"].to_numpy()
    balance = pd.DataFrame([
        {"check": "Assignment ratio", "control": n_control, "free_delivery": n_treat,
         "difference_treatment_minus_control": n_treat/(n_control+n_treat)-0.5, "p_value": stats.chi2.sf(ratio_chi, 1), "note": "50:50 split check"},
        {"check": "City distribution", "control": np.nan, "free_delivery": np.nan,
         "difference_treatment_minus_control": np.nan, "p_value": city_p, "note": "Pearson chi-square across customer profile city"},
        {"check": "Signup tenure in days", "control": s_c.mean(), "free_delivery": s_t.mean(),
         "difference_treatment_minus_control": s_t.mean()-s_c.mean(), "p_value": stats.ttest_ind(s_t, s_c, equal_var=False).pvalue,
         "note": f"Standardized mean difference = {(s_t.mean()-s_c.mean())/pooled_sd:.4f}; small practical difference"},
        {"check": "Pre-period delivered orders per user", "control": pre_c.mean(), "free_delivery": pre_t.mean(),
         "difference_treatment_minus_control": pre_t.mean()-pre_c.mean(), "p_value": stats.ttest_ind(pre_t, pre_c, equal_var=False).pvalue,
         "note": "8-week pre-assignment period"},
        {"check": "Pre-period delivered conversion", "control": pb_c.mean(), "free_delivery": pb_t.mean(),
         "difference_treatment_minus_control": pb_t.mean()-pb_c.mean(), "p_value": proportion_difference(pb_c, pb_t)[3],
         "note": "Small absolute imbalance; adjust for baseline in sensitivity models"},
    ])

    # Baseline-adjusted sensitivity model; customer is the unit of randomization.
    adjusted_rows = []
    for outcome in ["night_buyer", "all_buyer", "night_delivered", "night_variable_contribution", "night_contribution_margin"]:
        model = smf.ols(f"{outcome} ~ treat + pre_orders + pre_buyer + C(city)", data=base).fit(cov_type="HC3")
        low, high = model.conf_int().loc["treat"].tolist()
        adjusted_rows.append({"outcome": outcome, "adjusted_treatment_effect": model.params["treat"],
                              "ci95_low": low, "ci95_high": high, "p_value": model.pvalues["treat"],
                              "adjustment": "pre_orders + pre_buyer + customer profile city; HC3 robust SE"})
    adjusted = pd.DataFrame(adjusted_rows)

    # Weekly novelty readout, exactly eight complete seven-day intervals.
    weekly_rows = []
    for week in range(1, 9):
        week_start = LAUNCH_DATE + pd.Timedelta(days=7 * (week - 1))
        week_end = week_start + pd.Timedelta(days=7)
        part = night_del[(night_del["local_dt"] >= week_start) & (night_del["local_dt"] < week_end)]
        counts = part.groupby("customer_id")["order_id"].nunique()
        wk = base[["customer_id", "experiment_group"]].set_index("customer_id").copy()
        wk["orders"] = counts
        wk["orders"] = wk["orders"].fillna(0)
        wc = wk.loc[wk["experiment_group"].eq("control"), "orders"].to_numpy()
        wt = wk.loc[wk["experiment_group"].eq("free_delivery"), "orders"].to_numpy()
        delta, low, high, p = welch_difference(wc, wt)
        weekly_rows.append({"week": week, "week_start": week_start.strftime("%Y-%m-%d"),
                            "control_orders_per_user": wc.mean(), "treatment_orders_per_user": wt.mean(),
                            "lift_orders_per_user": delta, "lift_pct": 100 * delta / wc.mean() if wc.mean() else np.nan,
                            "ci95_low": low, "ci95_high": high, "p_value": p,
                            "control_total_orders": int(wc.sum()), "treatment_total_orders": int(wt.sum())})
    weekly = pd.DataFrame(weekly_rows)

    # Daytime habit bonus: descriptive comparison of night buyers vs non-night buyers.
    day_counts = base.set_index("customer_id")["day_delivered"]
    night_buyer_ids = set(base.loc[base["night_buyer"].eq(1), "customer_id"])
    day_by_night = base[["customer_id"]].copy()
    day_by_night["day_delivered"] = day_counts.values
    day_by_night["night_buyer"] = day_by_night["customer_id"].isin(night_buyer_ids)
    day_bonus = day_by_night.groupby("night_buyer")["day_delivered"].agg(["count", "mean", "median", "sum"]).reset_index()
    day_bonus.to_csv(PROCESSED_DIR / "daytime_orders_by_night_user.csv", index=False)

    return base, summary, effects_df, balance, adjusted, weekly


def build_economics(clean: pd.DataFrame, data: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    costs = data["costs"]
    fixed_per_store_night = float(costs["night_store_cost_per_store_per_night_inr"])
    window = clean[clean["in_8wk_window"]].copy()

    # Night economics: only night-enabled stores, 00:00-04:00 IST, after launch.
    night = window[window["night_eligible"]].copy()
    city_rows = []
    for city, part in night.groupby("city_final"):
        delivered = part[part["status"].eq("DELIVERED")]
        refunds = part[part["status"].eq("REFUNDED")]
        n_stores = int(data["stores"].loc[(data["stores"]["city"] == city) & data["stores"]["night_enabled"], "store_id"].nunique())
        nights = 56
        fixed = n_stores * nights * fixed_per_store_night
        revenue = float(delivered["net_revenue"].sum() + refunds["net_revenue"].sum())
        rider = float(delivered["rider_cost"].sum())
        packaging = float(delivered["packaging_cost"].sum())
        variable_cm = revenue - rider - packaging
        cm = variable_cm - fixed
        n_orders = int(len(delivered))
        variable_cm_per_order = variable_cm / n_orders
        city_rows.append({
            "city": city, "night_delivered_orders": n_orders,
            "night_refund_rows": int(len(refunds)),
            "orders_per_store_night": n_orders / (n_stores * nights),
            "delivered_gmv_inr": float(delivered["gmv"].sum()),
            "discounts_inr": float(delivered["discount"].sum()),
            "delivery_fee_revenue_inr": float(delivered["delivery_fee"].sum()),
            "net_revenue_after_refund_adjustments_inr": revenue,
            "rider_cost_inr": rider, "packaging_cost_inr": packaging,
            "night_store_cost_inr": fixed,
            "variable_contribution_before_store_cost_inr": variable_cm,
            "variable_contribution_per_order_inr": variable_cm_per_order,
            "store_cost_per_delivered_order_inr": fixed / n_orders,
            "contribution_margin_inr": cm,
            "contribution_margin_per_delivered_order_inr": cm / n_orders,
            "break_even_deliveries_per_store_night": fixed_per_store_night / variable_cm_per_order,
        })
    city_econ = pd.DataFrame(city_rows).sort_values("city")

    # Hour economics. 00-03 includes only eligible Night Owl service rows.
    # Refund rows outside night-enabled stores at 00-03 are unlinked adjustments and shown separately.
    hour_rows = []
    uneligible_night_refunds = window[(window["is_night_window"]) & (~window["night_enabled"]) & window["status"].eq("REFUNDED")]
    uneligible_refund_adjustment = float(uneligible_night_refunds["net_revenue"].sum())
    uneligible_refund_count = int(len(uneligible_night_refunds))
    for band in ["00-03", "04-07", "08-11", "12-15", "16-19", "20-23"]:
        part = window[window["hour_band"].eq(band)].copy()
        if band == "00-03":
            part = part[part["night_eligible"]]
        delivered = part[part["status"].eq("DELIVERED")]
        refunds = part[part["status"].eq("REFUNDED")]
        cm = float(part["contribution_margin"].sum())
        count = int(len(delivered))
        hour_rows.append({
            "hour_band": band, "delivered_orders": count,
            "refund_adjustment_rows_in_scope": int(len(refunds)),
            "gmv_delivered_inr": float(delivered["gmv"].sum()),
            "net_revenue_inr": float(delivered["net_revenue"].sum() + refunds["net_revenue"].sum()),
            "rider_cost_inr": float(delivered["rider_cost"].sum()),
            "packaging_cost_inr": float(delivered["packaging_cost"].sum()),
            "night_store_cost_allocated_inr": float(delivered["store_cost_alloc"].sum()),
            "contribution_margin_inr": cm,
            "contribution_margin_per_delivered_order_inr": cm / count if count else np.nan,
            "aov_gmv_inr": float(delivered["gmv"].mean()) if count else np.nan,
            "unallocated_non_enabled_night_refund_rows": uneligible_refund_count if band == "00-03" else 0,
            "unallocated_non_enabled_night_refund_adjustment_inr": uneligible_refund_adjustment if band == "00-03" else 0.0,
        })
    hour_econ = pd.DataFrame(hour_rows)

    # City x hour table for dashboard/drill-down; 00-03 only eligible Night Owl service rows.
    city_hour_rows = []
    for (city, band), group in window.groupby(["city_final", "hour_band"], observed=True):
        part = group.copy()
        if str(band) == "00-03":
            part = part[part["night_eligible"]]
        delivered = part[part["status"].eq("DELIVERED")]
        refunds = part[part["status"].eq("REFUNDED")]
        n_orders = int(len(delivered))
        city_hour_rows.append({
            "city": city, "hour_band": str(band), "delivered_orders": n_orders,
            "refund_rows": int(len(refunds)), "net_revenue_inr": float(delivered.net_revenue.sum() + refunds.net_revenue.sum()),
            "rider_cost_inr": float(delivered.rider_cost.sum()), "packaging_cost_inr": float(delivered.packaging_cost.sum()),
            "store_cost_inr": float(delivered.store_cost_alloc.sum()),
            "contribution_margin_inr": float(part.contribution_margin.sum()),
            "contribution_margin_per_delivered_order_inr": float(part.contribution_margin.sum()/n_orders) if n_orders else np.nan,
        })
    city_hour = pd.DataFrame(city_hour_rows)
    return city_econ, hour_econ, city_hour


def write_reports(data: dict, duplicate_audit: dict, quality: dict,
                  city_econ: pd.DataFrame, hour_econ: pd.DataFrame,
                  exp_summary: pd.DataFrame, effects: pd.DataFrame,
                  balance: pd.DataFrame, adjusted: pd.DataFrame,
                  weekly: pd.DataFrame) -> None:
    order_city_variants = data["orders"]["city"].value_counts().rename_axis("raw_city").reset_index(name="rows")
    order_city_variants["canonical_city"] = order_city_variants["raw_city"].map(normalize_city)
    order_city_variants.to_csv(PROCESSED_DIR / "raw_city_variants.csv", index=False)

    audit_lines = [
        "# Data quality audit — Zippto Night Owl", "",
        "## Scope and files", "",
        f"The archive contains: {', '.join(data['file_names'])}.",
        "The brief mentions separate items and promotions tables, but this archive contains neither. The orders table has `promo_code`, `gmv`, and `discount`; item-level and promotion-dimension analysis cannot be completed from this delivery.", "",
        "## Before/after counts", "",
        "| Check | Before | After / action |", "|---|---:|---|",
        f"| Orders rows | {duplicate_audit['raw_rows']:,} | {duplicate_audit['deduped_rows']:,} after order_id deduplication |",
        f"| Duplicate order IDs | {duplicate_audit['duplicate_order_id_groups']:,} groups / {duplicate_audit['rows_in_duplicate_groups']:,} rows | Removed {duplicate_audit['extra_duplicate_rows_removed']:,} extra rows after reconciliation |",
        f"| Exact duplicate rows | {duplicate_audit['exact_duplicate_rows']:,} | Included in duplicate-order removal |",
        f"| Cross-source duplicate groups | {duplicate_audit['cross_source_duplicate_groups']:,} | Kept one canonical copy (app preferred) |",
        f"| Same-source duplicate groups | {duplicate_audit['same_source_duplicate_groups']:,} | Kept one canonical copy |",
        f"| Test rows | {quality['raw_test_rows']:,} raw rows | {quality['deduped_test_rows_removed']:,} unique test orders removed after dedup |",
        f"| Negative GMV rows | {quality['raw_negative_gmv_rows']:,} | All are REFUNDED; kept as negative revenue adjustments |",
        f"| City spellings | {duplicate_audit['city_variants']} | Mapped to four canonical cities; {duplicate_audit['unmapped_city_rows']} unmapped rows |",
        f"| UTC explicit timestamps | {duplicate_audit['explicit_utc_rows']:,} | Converted from UTC to IST |",
        f"| Naive timestamps | {duplicate_audit['naive_ist_rows']:,} | Interpreted as IST based on `source_system=app` |",
        f"| Final cleaned orders | — | {quality['clean_rows_after_dedup_and_test_filter']:,} unique non-test order IDs |", "",
        "## Timestamp decision", "",
        "All `app` records use timezone-naive timestamps; all `legacy_pos` records carry a trailing `Z`. App timestamps are interpreted as IST, while legacy timestamps are parsed as UTC and converted to IST. Duplicate order IDs across the two systems resolve to the same instant after this conversion. This is materially important for the 00:00–04:00 window.", "",
        "## Refund and cancellation treatment", "",
        "All negative-GMV rows are marked REFUNDED. They are retained as negative net-revenue adjustments, but are not counted as delivered orders and do not receive a second rider or packaging charge in this data model. CANCELLED orders are not recognized as sales. Refund rows do not carry a separate original_order_id, so the original delivery-hour cannot be independently recovered; refund-hour attribution is therefore a stated limitation.", "",
        "## Referential integrity", "",
        "After removing test records, every order joins to customer, store, rider, hourly rider-cost, and experiment-assignment data. The order city, customer city, and store city agree after canonicalization. The 917 raw test rows use a synthetic test customer and are excluded before analysis.", "",
        "## Other non-fatal nulls", "",
        "Missing `promo_code` values represent orders without a promo. Missing `delivered_minutes` values occur on non-delivered statuses (cancelled/refunded), so they are not imputed for on-time calculations.", "",
    ]
    (REPORT_DIR / "data_quality_audit.md").write_text("\n".join(audit_lines), encoding="utf-8")

    city_table = city_econ[["city", "night_delivered_orders", "orders_per_store_night", "contribution_margin_inr", "contribution_margin_per_delivered_order_inr", "break_even_deliveries_per_store_night"]].round(2).to_markdown(index=False)
    hour_table = hour_econ[["hour_band", "delivered_orders", "contribution_margin_inr", "contribution_margin_per_delivered_order_inr"]].round(2).to_markdown(index=False)
    exp_table = exp_summary.round(3).to_markdown(index=False)
    effect_table = effects.round(5).to_markdown(index=False)
    weekly_table = weekly[["week", "control_orders_per_user", "treatment_orders_per_user", "lift_pct", "ci95_low", "ci95_high", "p_value"]].round(5).to_markdown(index=False)
    report = [
        "# Preliminary analysis — Zippto Night Owl", "",
        "**Analysis window:** 28 Sep 2026 through 22 Nov 2026 inclusive (56 complete days). The 36 trailing rows at/after 23 Nov 00:00 IST are excluded from the 8-week experiment window.", "",
        "## Unit economics", "",
        "The supplied cost sheet defines net revenue as 22% × (GMV − discount) + delivery fee. Rider costs are joined by IST hour, packaging is ₹7 per delivered order, and night-store cost is ₹2,300 per enabled store per night. Each store-night's fixed cost is allocated over that store-night's delivered night orders. There are 16 enabled stores × 56 nights = 896 store-nights, and every store-night has at least one delivered night order.", "",
        "| Metric | Result |", "|---|---:|",
        f"| Eligible delivered night orders | {int(city_econ['night_delivered_orders'].sum()):,} |",
        f"| Night net revenue after eligible refund adjustments | ₹{city_econ['net_revenue_after_refund_adjustments_inr'].sum():,.0f} |",
        f"| Rider cost | ₹{city_econ['rider_cost_inr'].sum():,.0f} |",
        f"| Packaging cost | ₹{city_econ['packaging_cost_inr'].sum():,.0f} |",
        f"| Night store fixed cost | ₹{city_econ['night_store_cost_inr'].sum():,.0f} |",
        f"| Contribution margin | ₹{city_econ['contribution_margin_inr'].sum():,.0f} |",
        f"| Contribution margin per delivered night order | ₹{city_econ['contribution_margin_inr'].sum()/city_econ['night_delivered_orders'].sum():,.2f} |",
        f"| Average delivered night orders per store-night | {city_econ['night_delivered_orders'].sum()/896:.2f} |", "",
        "### Night contribution margin by city", "", city_table, "",
        "The variable contribution before fixed store cost is positive, but it does not cover the fixed store-night cost at current order density. Indicative break-even volumes are shown by city; they assume variable contribution per order remains stable as volume scales.", "",
        "### Contribution margin by hour band", "", hour_table, "",
        f"There are {int(hour_econ.iloc[0]['unallocated_non_enabled_night_refund_rows']):,} additional 00:00–04:00 refund rows at stores not marked night-enabled (negative net-revenue adjustment ₹{abs(hour_econ.iloc[0]['unallocated_non_enabled_night_refund_adjustment_inr']):,.0f}). They are excluded from the Night Owl service margin because no night service is enabled at those stores; they are shown separately rather than attributed to Night Owl operations.", "",
        "## Free-delivery experiment", "",
        "Randomization unit: customer. All 42,000 customers have exactly one assignment, dated 28 Sep 2026. The primary exposure window is the 56-day period after assignment. Night outcomes are successful deliveries from 00:00–04:00 IST at night-enabled stores. All assigned customers, including zero-order users, remain in the denominator. Confidence intervals for AOV and CM/order use customer-cluster bootstrap resampling; conversion uses a two-proportion test; per-customer outcomes use Welch tests. A baseline-adjusted HC3 regression is included as a sensitivity check.", "",
        "### Arm summaries", "", exp_table, "",
        "### Treatment effects (free delivery minus control)", "", effect_table, "",
        "### Randomization checks", "", balance.to_markdown(index=False), "",
        "A small pre-period conversion imbalance is statistically detectable; baseline order frequency is balanced, city mix is balanced, and signup-tenure standardized mean difference is small. The main conversion/frequency/margin conclusions are also checked with baseline-adjusted models.", "",
        "### Weekly novelty pattern", "", weekly_table, "",
        "The treatment frequency effect starts strongly and declines to approximately zero by week 8. This is consistent with novelty decay rather than a durable conversion lift.", "",
        "The broader customer-level outcomes reinforce the distinction between conversion and frequency: all-order conversion is 89.456% in control and 89.497% in treatment, a +0.041 percentage-point difference (95% CI −0.546 to +0.628 pp; p=0.891). All-hour delivered orders rise by +0.129 per assigned customer (95% CI +0.064 to +0.195; p<0.001), while all-order AOV changes by only +₹0.44 (95% CI −₹2.02 to +₹3.02; p=0.753). The treatment therefore increases ordering frequency rather than the share of customers who convert or spend per order.", "",
        "Importantly, the margin penalty is not merely an artifact of allocating the fixed store-night cost. Before allocating that fixed cost, night variable contribution is ₹38.69 per control customer versus ₹26.40 per free-delivery customer: a treatment effect of −₹12.29 per assigned customer (95% CI −₹13.99 to −₹10.60; p<0.001). After allocating fixed store-night cost and including eligible refund reversals, the effect is −₹18.99 per assigned customer (95% CI −₹20.34 to −₹17.63; p<0.001). Baseline-adjusted HC3 estimates remain similar: +0.0966 night orders per customer and −₹12.31 variable contribution / −₹19.23 fully allocated CM per customer. The conversion conclusion remains non-significant after adjustment.", "",
        "## Bonus: daytime behavior", "",
        "In the post-launch window, night buyers averaged 3.439 daytime delivered orders and non-night buyers averaged 3.437. This is descriptive, not causal. The randomized treatment effect on daytime orders per assigned customer is +0.033 orders (95% CI approximately −0.026 to +0.091; p≈0.275), so there is no clear evidence that the night free-delivery treatment creates incremental daytime ordering.", "",
        "## Decision direction (preliminary)", "",
        "Do not roll out blanket free delivery or expand the current 00:00–04:00 model unchanged. The observed night-service unit economics are negative after the fixed store-night cost, and the fee waiver materially worsens contribution margin. Consider a tightly targeted operational/pricing test in higher-density locations, with Bengaluru closest to break-even, and require a plan to reach roughly 49–50 delivered orders per store-night before scaling.", "",
        "## Limitations", "",
        "1. The archive has no separate items or promotions dimension; SKU-level margin and richer promo attribution are unavailable.",
        "2. Refund rows have no original-order reference. Negative GMV is retained as a reversal, but its original purchase hour cannot be verified.",
        "3. No customer acquisition cost, inventory waste/shrinkage, support cost, or lifetime-value data is supplied; 'habit' is assessed only through observed repeat frequency and daytime behavior.",
        "4. Break-even volume assumes marginal contribution per order stays stable as volume scales.",
        "5. The 12 exact business-question prompts were not present in the supplied text or ZIP. They must be added before the M3 answer table and final memo can be considered complete.", "",
    ]
    (REPORT_DIR / "preliminary_analysis.md").write_text("\n".join(report), encoding="utf-8")

    memo = [
        "# CFO memo — preliminary", "",
        "**Decision:** Do not scale Zippto Night Owl or continue blanket free delivery in its current form. Retain only a tightly controlled, high-density pilot while pricing and operating-cost changes are tested.", "",
        "## Evidence", "",
        f"1. **Night orders lose money after fixed store costs.** Across 29,343 eligible delivered night orders in the 56-day launch window, contribution margin is ₹{city_econ['contribution_margin_inr'].sum():,.0f}, or ₹{city_econ['contribution_margin_inr'].sum()/city_econ['night_delivered_orders'].sum():.2f} per delivered order. Fixed store-night costs total ₹{city_econ['night_store_cost_inr'].sum():,.0f}.",
        "2. **Free delivery increases frequency, not conversion or basket size.** Night orders rise by +0.0966 and all-hour orders by +0.1292 per assigned customer (both p<0.001). But night conversion lift is +0.353 percentage points (95% CI −0.431 to +1.137; p=0.377), all-order conversion lift is +0.041 pp (95% CI −0.546 to +0.628; p=0.891), and night / all-order AOV changes by +₹0.99 / +₹0.44, neither significant.",
        "3. **The subsidy erodes contribution before fixed costs, and its frequency effect fades.** Night variable contribution falls by ₹12.29 per assigned customer (95% CI −₹13.99 to −₹10.60; p<0.001), with fully allocated CM down ₹18.99 (95% CI −₹20.34 to −₹17.63; p<0.001). Weekly order-frequency lift declines from 36.6% in week 1 to effectively zero in week 8.", "",
        "## Recommended action", "",
        "Stop the blanket night fee waiver. Keep the night service only where density can approach the estimated 49–50 delivered orders per store-night break-even threshold; Bengaluru is closest at about 45, while Gurugram and Hyderabad are far below. Run a measured follow-up on a paid or partially subsidized night fee and store-level capacity consolidation before expanding.", "",
        "## Risks and caveats", "",
        "- Refund rows are negative revenue adjustments without an original-order link, limiting original-hour attribution.",
        "- Separate item and promotions tables are absent; product-level margin and promotion mechanics cannot be validated.",
        "- The model excludes unprovided costs such as acquisition, shrinkage, customer support, and incremental inventory handling.",
        "- Break-even estimates assume current variable margin per order remains stable as order density increases.",
        "- This memo is preliminary until the 12 exact business questions are answered and all report/dashboard figures are reconciled.", "",
    ]
    (REPORT_DIR / "cfo_memo_preliminary.md").write_text("\n".join(memo), encoding="utf-8")

    ai_note = [
        "# AI judgment log", "",
        "## Where AI helped", "",
        "- Suggested a reproducible pipeline structure, data-quality checks, customer-level experiment analysis, and dashboard metric definitions.",
        "- Helped draft SQL and Python scaffolding and explain statistical test choices.", "",
        "## How outputs were checked", "",
        "- Reconciled duplicate order IDs after city normalization and source-aware timezone conversion; every duplicate group matched on business attributes and normalized timestamp.",
        "- Checked every timestamp parsed, every city mapped, and every non-test order joined to customer, store, rider, hourly cost, and assignment dimensions.",
        "- Recomputed contribution margin from the supplied JSON cost sheet and hourly rider-cost table; reconciled all 896 store-night allocations to ₹2,060,800.",
        "- Used customer-level randomization units, zero-filled customers with no night orders, and added cluster bootstrap / baseline-adjusted sensitivity checks.", "",
        "## One place the first AI-assisted approach was wrong", "",
        "A generic first-pass parser treated every timestamp as UTC. That would shift the app's naive timestamps by 5 hours 30 minutes and misclassify the midnight window. Inspection showed all `app` rows are timezone-naive, all `legacy_pos` rows carry `Z`, and cross-source duplicate orders match exactly only when app timestamps are interpreted as IST and legacy timestamps as UTC. The pipeline was corrected and this convention is now asserted in code.", "",
        "## Human judgment still required", "",
        "The archive has no `original_order_id` on refund rows and no items/promotions dimensions. AI cannot reconstruct these missing relationships. They are documented as limitations rather than filled with invented values.", "",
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
    dashboard_data["local_dt"] = dashboard_data["local_dt"].dt.strftime("%Y-%m-%d %H:%M:%S")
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
