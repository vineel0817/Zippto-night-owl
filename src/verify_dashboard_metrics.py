"""Verify that all dashboard DuckDB queries match Phase 2 outputs exactly."""

from __future__ import annotations

import sys
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_DIR = PROJECT_ROOT / "app"
RESULTS_DIR = PROJECT_ROOT / "analysis_results"
sys.path.insert(0, str(APP_DIR))

from data_access import (  # noqa: E402
    ALL_CITIES,
    get_city_net_gmv,
    get_city_night_contribution_margin,
    get_contribution_margin_night_vs_day,
    get_executive_kpis,
    get_experiment_analysis,
    get_night_repeat_analysis,
    get_night_vs_day_performance,
    get_refund_analysis,
)


def main() -> None:
    """Assert dashboard DuckDB metrics (all cities) match Phase 2 CSV outputs."""
    kpis = get_executive_kpis(ALL_CITIES)
    q1 = pd.read_csv(RESULTS_DIR / "q01_delivered_orders.csv").iloc[0]
    q3 = pd.read_csv(RESULTS_DIR / "q03_night_order_share.csv").iloc[0]
    q10 = pd.read_csv(RESULTS_DIR / "q10_duplicate_orders_removed.csv").iloc[0]
    q11 = pd.read_csv(RESULTS_DIR / "q11_raw_utc_rows.csv").iloc[0]

    assert kpis["delivered_16w"] == int(q1["delivered_orders_count"])
    assert kpis["night_orders"] == int(q3["night_orders"])
    assert round(kpis["night_share_pct"], 4) == float(q3["night_order_share_pct"])
    assert kpis["duplicates_removed"] == int(q10["total_duplicate_order_rows_removed"])
    assert kpis["raw_utc_rows"] == int(q11["raw_utc_rows"])

    # Q2 Net GMV by city
    dash_q2 = get_city_net_gmv(ALL_CITIES)
    ref_q2 = pd.read_csv(RESULTS_DIR / "q02_net_gmv_by_city.csv")
    pd.testing.assert_frame_equal(dash_q2, ref_q2)

    # Q4 & Q5 Night vs Day AOV & On-time %
    dash_perf = get_night_vs_day_performance(ALL_CITIES)
    ref_q4 = pd.read_csv(RESULTS_DIR / "q04_aov_night_vs_day.csv")
    ref_q5 = pd.read_csv(RESULTS_DIR / "q05_ontime_pct_night_vs_day.csv")
    assert list(dash_perf["avg_order_value_inr"]) == list(ref_q4["avg_order_value_inr"])
    assert list(dash_perf["on_time_pct"]) == list(ref_q5["on_time_pct"])

    # Q6 Night vs Day Contribution Margin
    dash_q6 = get_contribution_margin_night_vs_day(ALL_CITIES).drop(columns=["is_night"])
    ref_q6 = pd.read_csv(RESULTS_DIR / "q06_contribution_margin_night_vs_day.csv")
    pd.testing.assert_frame_equal(dash_q6, ref_q6)

    # Q7 City Night Contribution Margin
    dash_q7 = get_city_night_contribution_margin(ALL_CITIES)
    ref_q7 = pd.read_csv(RESULTS_DIR / "q07_city_most_negative_night_cm.csv")
    pd.testing.assert_frame_equal(dash_q7, ref_q7)

    # Q8 Night Repeat Rate
    dash_q8, _ = get_night_repeat_analysis(ALL_CITIES)
    ref_q8 = pd.read_csv(RESULTS_DIR / "q08_night_repeat_rate.csv")
    pd.testing.assert_frame_equal(dash_q8, ref_q8)

    # Q9 Refund Rate
    dash_q9, _ = get_refund_analysis(ALL_CITIES)
    ref_q9 = pd.read_csv(RESULTS_DIR / "q09_refund_rate_night_vs_day.csv").drop(columns=[])
    pd.testing.assert_frame_equal(dash_q9.drop(columns=["is_night"]), ref_q9)

    # Q12 Experiment Lift
    dash_q12, _ = get_experiment_analysis(ALL_CITIES)
    ref_q12 = pd.read_csv(RESULTS_DIR / "q12_experiment_lift.csv")
    assert list(dash_q12["night_orders_per_assigned_user"]) == list(ref_q12["night_orders_per_assigned_user"])
    assert list(dash_q12["pct_lift_vs_control"]) == list(ref_q12["pct_lift_vs_control"])

    # Also test single-city filtering works without SQL errors
    for city in ALL_CITIES:
        assert get_executive_kpis([city])["delivered_16w"] > 0
        assert len(get_city_night_contribution_margin([city])) == 1

    print("ALL DASHBOARD METRICS MATCH PHASE 2 OUTPUTS 100% AND ALL CITY FILTERS PASS!")


if __name__ == "__main__":
    main()
