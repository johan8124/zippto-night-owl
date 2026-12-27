from pathlib import Path
import math
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"


def load_csv(name: str) -> pd.DataFrame:
    path = PROC / name
    assert path.exists(), f"Missing output: {path}"
    return pd.read_csv(path)


def test_quality_counts_reconcile():
    q = load_csv("data_quality_summary.csv").set_index("check")["value"].to_dict()
    assert int(q["raw_rows"]) == 340_249
    assert int(q["raw_unique_order_ids"]) == 336_547
    assert int(q["extra_duplicate_rows_removed"]) == 3_702
    assert int(q["raw_test_rows"]) == 917
    assert int(q["deduped_test_rows_removed"]) == 900
    assert int(q["clean_rows_after_dedup_and_test_filter"]) == 335_647
    assert int(q["unmapped_city_rows"]) == 0
    assert int(q["duplicate_groups_with_business_conflicts_after_normalization"]) == 0


def test_night_margin_reconciles_to_city_rollup():
    by_city = load_csv("night_economics_by_city.csv")
    assert int(by_city["night_delivered_orders"].sum()) == 29_343
    assert math.isclose(by_city["contribution_margin_inr"].sum(), -714_893.0512, abs_tol=0.02)
    assert math.isclose(by_city["night_store_cost_inr"].sum(), 2_060_800.0, abs_tol=0.01)


def test_experiment_includes_non_significant_conversion_and_frequency_lift():
    effects = load_csv("experiment_effects.csv").set_index("metric")
    conversion = effects.loc["Night successful conversion"]
    frequency = effects.loc["Night delivered orders per assigned user"]
    assert conversion["ci95_low"] < 0 < conversion["ci95_high"]
    assert float(conversion["p_value"]) > 0.05
    assert frequency["ci95_low"] > 0
    assert float(frequency["p_value"]) < 0.001


def test_experiment_customer_count_is_full_assignment_population():
    summary = load_csv("experiment_summary.csv")
    assert int(summary["assigned_users"].sum()) == 42_000
    assert set(summary["experiment_group"]) == {"control", "free_delivery"}


def test_week_eight_novelty_effect_is_near_zero():
    weekly = load_csv("experiment_weekly_trend.csv").set_index("week")
    assert abs(float(weekly.loc[8, "lift_orders_per_user"])) < 0.001
    assert float(weekly.loc[8, "p_value"]) > 0.05


def test_all_order_frequency_lifts_but_conversion_and_aov_do_not():
    effects = load_csv("experiment_effects.csv").set_index("metric")
    all_conversion = effects.loc["All-order successful conversion"]
    all_frequency = effects.loc["All delivered orders per assigned user"]
    all_aov = effects.loc["All-order AOV"]
    assert all_conversion["ci95_low"] < 0 < all_conversion["ci95_high"]
    assert float(all_conversion["p_value"]) > 0.05
    assert all_frequency["ci95_low"] > 0
    assert float(all_frequency["p_value"]) < 0.001
    assert all_aov["ci95_low"] < 0 < all_aov["ci95_high"]
    assert float(all_aov["p_value"]) > 0.05


def test_free_delivery_reduces_variable_contribution_before_fixed_cost():
    effects = load_csv("experiment_effects.csv").set_index("metric")
    variable_cm = effects.loc["Night variable contribution per assigned user"]
    assert float(variable_cm["treatment_minus_control"]) < -12.0
    assert float(variable_cm["ci95_high"]) < 0
    assert float(variable_cm["p_value"]) < 0.001


def test_refunds_are_linked_to_original_orders():
    q = load_csv("data_quality_summary.csv").set_index("check")["value"].to_dict()
    assert int(q["clean_refund_rows_linked_to_original"]) == 10_005
    assert int(q["refund_rows_without_original"]) == 0


def test_city_hour_economics_covers_all_24_combinations():
    city_hour = load_csv("economics_by_city_and_hour.csv")
    assert len(city_hour) == 24
    night = city_hour[city_hour["hour_band"] == "00-03"]
    assert len(night) == 4
    worst = night.loc[night["contribution_margin_per_delivered_order_inr"].idxmin()]
    assert worst["city"] == "Hyderabad"
    assert math.isclose(float(worst["contribution_margin_per_delivered_order_inr"]), -54.6730718, abs_tol=0.01)


def test_m3_answer_table_has_all_12_official_questions():
    path = ROOT / "reports" / "12_business_questions.md"
    content = path.read_text(encoding="utf-8")
    for number in range(1, 13):
        assert f"| {number} |" in content
    assert "Pending official prompt" not in content
    assert (ROOT / "sql" / "12_business_questions.sql").exists()


def test_experiment_margin_effect_uses_parent_linked_refunds():
    effects = load_csv("experiment_effects.csv").set_index("metric")
    variable_cm = effects.loc["Night variable contribution per assigned user"]
    allocated_cm = effects.loc["Contribution margin per assigned user"]
    assert math.isclose(float(variable_cm["treatment_minus_control"]), -12.73411217, abs_tol=0.01)
    assert math.isclose(float(allocated_cm["treatment_minus_control"]), -19.42778098, abs_tol=0.01)
    assert float(variable_cm["ci95_high"]) < 0 and float(allocated_cm["ci95_high"]) < 0
