"""Build zippto.duckdb, run all 12 SQL queries, save outputs, and verify in Pandas.

This script:
1. Creates/updates ``zippto.duckdb`` at the project root by loading the cleaned
   CSV files from ``cleaned_data/`` plus read-only cost parameters and raw
   order audit rows from ``data/raw/`` (never modifying any CSV files).
2. Executes all 12 ``.sql`` query files in ``sql/`` and saves each output table
   into ``analysis_results/``.
3. Independently computes all 12 business metrics using Pandas and asserts that
   every SQL result matches Pandas within floating-point rounding precision.
"""

from __future__ import annotations

import json
from pathlib import Path
import duckdb
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
CLEANED_DIR = PROJECT_ROOT / "cleaned_data"
SQL_DIR = PROJECT_ROOT / "sql"
RESULTS_DIR = PROJECT_ROOT / "analysis_results"
DB_PATH = PROJECT_ROOT / "zippto.duckdb"


def load_duckdb_tables(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """Load cleaned CSV tables, cost parameters, and raw audit orders into DuckDB."""
    csv_tables = {
        "orders_delivered": CLEANED_DIR / "orders_delivered.csv",
        "refunds_cleaned": CLEANED_DIR / "refunds_cleaned.csv",
        "orders_cancelled": CLEANED_DIR / "orders_cancelled.csv",
        "customers": CLEANED_DIR / "customers.csv",
        "stores": CLEANED_DIR / "stores.csv",
        "riders": CLEANED_DIR / "riders.csv",
        "experiment_assignment": CLEANED_DIR / "experiment_assignment.csv",
        "cost_rider_by_hour": CLEANED_DIR / "cost_rider_by_hour.csv",
        "raw_orders": RAW_DIR / "orders.csv",
    }

    row_counts: dict[str, int] = {}
    for table_name, csv_path in csv_tables.items():
        path_sql = csv_path.as_posix().replace("'", "''")
        if table_name == "raw_orders":
            con.execute(
                f"CREATE OR REPLACE TABLE {table_name} AS "
                f"SELECT * FROM read_csv_auto('{path_sql}', header=true, types={{'created_at': 'VARCHAR'}});"
            )
        else:
            con.execute(
                f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM read_csv_auto('{path_sql}', header=true);"
            )
        cnt = con.execute(f"SELECT COUNT(*) FROM {table_name};").fetchone()[0]
        row_counts[table_name] = int(cnt)

    cost_sheet = json.loads((RAW_DIR / "cost_sheet.json").read_text(encoding="utf-8"))
    con.execute(
        """
        CREATE OR REPLACE TABLE cost_parameters AS
        SELECT
            ?::DOUBLE AS gross_margin_on_goods,
            ?::DOUBLE AS packaging_cost_per_order,
            ?::DOUBLE AS night_store_cost_per_store_per_night_inr;
        """,
        [
            float(cost_sheet["gross_margin_on_goods"]),
            float(cost_sheet["packaging_cost_per_order"]),
            float(cost_sheet["night_store_cost_per_store_per_night_inr"]),
        ],
    )
    row_counts["cost_parameters"] = 1
    return row_counts


def run_all_sql_queries(con: duckdb.DuckDBPyConnection) -> dict[str, pd.DataFrame]:
    """Execute each .sql file in sql/ and save individual CSV outputs."""
    sql_files = sorted(SQL_DIR.glob("q*.sql"))
    if len(sql_files) != 12:
        raise RuntimeError(f"Expected 12 SQL files in {SQL_DIR}, found {len(sql_files)}")

    outputs: dict[str, pd.DataFrame] = {}
    for sql_file in sql_files:
        query_sql = sql_file.read_text(encoding="utf-8")
        try:
            df = con.execute(query_sql).fetchdf()
        except Exception as exc:  # pragma: no cover - surfaced explicitly per requirement
            raise RuntimeError(f"SQL execution error in {sql_file.name}: {exc}") from exc

        out_csv = RESULTS_DIR / f"{sql_file.stem}.csv"
        df.to_csv(out_csv, index=False)
        outputs[sql_file.stem] = df
    return outputs


def verify_with_pandas(sql_outputs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Independently compute all 12 metrics in Pandas and compare with SQL outputs."""
    deliv = pd.read_csv(CLEANED_DIR / "orders_delivered.csv")
    refunds = pd.read_csv(CLEANED_DIR / "refunds_cleaned.csv")
    stores = pd.read_csv(CLEANED_DIR / "stores.csv")
    exp = pd.read_csv(CLEANED_DIR / "experiment_assignment.csv")
    rider_cost = pd.read_csv(CLEANED_DIR / "cost_rider_by_hour.csv")
    raw_orders = pd.read_csv(RAW_DIR / "orders.csv")
    cost_sheet = json.loads((RAW_DIR / "cost_sheet.json").read_text(encoding="utf-8"))

    gm_rate = float(cost_sheet["gross_margin_on_goods"])
    pkg_cost = float(cost_sheet["packaging_cost_per_order"])
    store_night_cost = float(cost_sheet["night_store_cost_per_store_per_night_inr"])

    since = deliv[deliv["is_since_launch"] == True].copy()
    since_night = since[since["is_night"] == True]
    since_day = since[since["is_night"] == False]

    # Attach refund amounts to parent delivered orders since launch.
    ref_map = refunds.set_index("base_order_id")["gmv"].abs()
    since["refunded_gmv"] = since["order_id"].map(ref_map).fillna(0.0)

    # Calendar nights since launch x night-enabled stores.
    launch_days = pd.date_range(since["order_date_ist"].min(), since["order_date_ist"].max(), freq="D")
    night_stores = stores[stores["night_enabled"] == True]
    total_night_store_cost = len(night_stores) * len(launch_days) * store_night_cost

    since_econ = since.merge(rider_cost, left_on="order_hour_ist", right_on="hour", how="left")
    since_econ["net_rev"] = gm_rate * (since_econ["gmv"] - since_econ["discount"]) + since_econ["delivery_fee"]

    checks: list[dict[str, object]] = []

    def add_check(q_id: str, metric: str, sql_val: object, pd_val: object, tol: float = 0.01) -> None:
        if isinstance(sql_val, (int, float)) and isinstance(pd_val, (int, float)):
            passed = abs(float(sql_val) - float(pd_val)) <= tol
        else:
            passed = str(sql_val) == str(pd_val)
        checks.append(
            {
                "question": q_id,
                "metric": metric,
                "sql_value": sql_val,
                "pandas_value": pd_val,
                "match": passed,
            }
        )

    # Q1
    q1 = sql_outputs["q01_delivered_orders"]
    add_check("Q1", "Delivered orders (16 weeks)", int(q1["delivered_orders_count"].iloc[0]), len(deliv), tol=0)

    # Q2
    q2 = sql_outputs["q02_net_gmv_by_city"]
    pd_net_gmv = (since.groupby("city")["gmv"].sum() - since.groupby("city")["refunded_gmv"].sum()).sort_values(ascending=False)
    for idx, city in enumerate(pd_net_gmv.index, start=1):
        sql_row = q2[q2["city"] == city].iloc[0]
        add_check("Q2", f"Net GMV rank {idx} ({city})", float(sql_row["net_gmv_inr"]), round(float(pd_net_gmv[city]), 2))

    # Q3
    q3 = sql_outputs["q03_night_order_share"]
    pd_night_share = round(100.0 * len(since_night) / len(since), 4)
    add_check("Q3", "Night order share (%)", float(q3["night_order_share_pct"].iloc[0]), pd_night_share, tol=1e-4)

    # Q4
    q4 = sql_outputs["q04_aov_night_vs_day"]
    add_check("Q4", "Night AOV (INR)", float(q4.iloc[0]["avg_order_value_inr"]), round(float(since_night["gmv"].mean()), 2))
    add_check("Q4", "Day AOV (INR)", float(q4.iloc[1]["avg_order_value_inr"]), round(float(since_day["gmv"].mean()), 2))

    # Q5
    q5 = sql_outputs["q05_ontime_pct_night_vs_day"]
    pd_night_ot = round(100.0 * (since_night["delivered_minutes"] <= since_night["promised_minutes"]).mean(), 4)
    pd_day_ot = round(100.0 * (since_day["delivered_minutes"] <= since_day["promised_minutes"]).mean(), 4)
    add_check("Q5", "Night On-Time %", float(q5.iloc[0]["on_time_pct"]), pd_night_ot, tol=1e-4)
    add_check("Q5", "Day On-Time %", float(q5.iloc[1]["on_time_pct"]), pd_day_ot, tol=1e-4)

    # Q6
    q6 = sql_outputs["q06_contribution_margin_night_vs_day"]
    night_e = since_econ[since_econ["is_night"] == True]
    day_e = since_econ[since_econ["is_night"] == False]
    pd_night_cm = round((night_e["net_rev"].sum() - night_e["rider_cost_per_order"].sum() - pkg_cost * len(night_e) - total_night_store_cost) / len(night_e), 2)
    pd_day_cm = round((day_e["net_rev"].sum() - day_e["rider_cost_per_order"].sum() - pkg_cost * len(day_e)) / len(day_e), 2)
    add_check("Q6", "Night CM per order (INR)", float(q6.iloc[0]["contribution_margin_per_order_inr"]), pd_night_cm)
    add_check("Q6", "Day CM per order (INR)", float(q6.iloc[1]["contribution_margin_per_order_inr"]), pd_day_cm)

    # Q7
    q7 = sql_outputs["q07_city_most_negative_night_cm"]
    city_store_counts = night_stores.groupby("city")["store_id"].count()
    pd_city_cm = {}
    for city, grp in night_e.groupby("city"):
        city_fixed = int(city_store_counts[city]) * len(launch_days) * store_night_cost
        pd_city_cm[city] = round((grp["net_rev"].sum() - grp["rider_cost_per_order"].sum() - pkg_cost * len(grp) - city_fixed) / len(grp), 2)
    worst_city_pd = min(pd_city_cm, key=pd_city_cm.get)
    add_check("Q7", "Worst Night CM city", str(q7.iloc[0]["city"]), worst_city_pd)
    add_check("Q7", f"Worst Night CM/order ({worst_city_pd})", float(q7.iloc[0]["contribution_margin_per_night_order_inr"]), pd_city_cm[worst_city_pd])

    # Q8
    q8 = sql_outputs["q08_night_repeat_rate"]
    cust_counts = since_night.groupby("customer_id").size()
    pd_repeat = round(100.0 * (cust_counts >= 2).sum() / len(cust_counts), 4)
    add_check("Q8", "Night repeat rate (%)", float(q8["night_repeat_rate_pct"].iloc[0]), pd_repeat, tol=1e-4)

    # Q9
    q9 = sql_outputs["q09_refund_rate_night_vs_day"]
    night_r = since[since["is_night"] == True]
    day_r = since[since["is_night"] == False]
    pd_night_ref_rate = round(100.0 * night_r["refunded_gmv"].sum() / night_r["gmv"].sum(), 4)
    pd_day_ref_rate = round(100.0 * day_r["refunded_gmv"].sum() / day_r["gmv"].sum(), 4)
    add_check("Q9", "Night refund rate (%)", float(q9.iloc[0]["refund_rate_gmv_pct"]), pd_night_ref_rate, tol=1e-4)
    add_check("Q9", "Day refund rate (%)", float(q9.iloc[1]["refund_rate_gmv_pct"]), pd_day_ref_rate, tol=1e-4)

    # Q10
    q10 = sql_outputs["q10_duplicate_orders_removed"]
    pd_dups = int(raw_orders["order_id"].duplicated().sum())
    add_check("Q10", "Duplicate order rows removed", int(q10["total_duplicate_order_rows_removed"].iloc[0]), pd_dups, tol=0)

    # Q11
    q11 = sql_outputs["q11_raw_utc_rows"]
    pd_utc = int(((raw_orders["source_system"] == "legacy_pos") | raw_orders["created_at"].astype(str).str.endswith("Z")).sum())
    add_check("Q11", "Raw UTC rows", int(q11["raw_utc_rows"].iloc[0]), pd_utc, tol=0)

    # Q12
    q12 = sql_outputs["q12_experiment_lift"]
    night_by_cust = since_night.groupby("customer_id").size()
    exp_m = exp.copy()
    exp_m["night_orders"] = exp_m["customer_id"].map(night_by_cust).fillna(0).astype(int)
    grp_rates = exp_m.groupby("experiment_group")["night_orders"].mean()
    pd_free_rate = round(float(grp_rates["free_delivery"]), 6)
    pd_ctrl_rate = round(float(grp_rates["control"]), 6)
    pd_lift = round(100.0 * (grp_rates["free_delivery"] - grp_rates["control"]) / grp_rates["control"], 4)
    sql_free = q12[q12["experiment_group"] == "free_delivery"].iloc[0]
    sql_ctrl = q12[q12["experiment_group"] == "control"].iloc[0]
    add_check("Q12", "Free delivery orders/user", float(sql_free["night_orders_per_assigned_user"]), pd_free_rate, tol=1e-6)
    add_check("Q12", "Control orders/user", float(sql_ctrl["night_orders_per_assigned_user"]), pd_ctrl_rate, tol=1e-6)
    add_check("Q12", "Experiment % lift", float(sql_free["pct_lift_vs_control"]), pd_lift, tol=1e-4)

    ver_df = pd.DataFrame(checks)
    if not ver_df["match"].all():
        mismatches = ver_df[~ver_df["match"]]
        raise AssertionError(f"SQL vs Pandas verification failed:\n{mismatches}")
    return ver_df


def build_summary_table(sql_outputs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Create a tidy summary CSV of all 12 business answers."""
    q1 = sql_outputs["q01_delivered_orders"].iloc[0]
    q2 = sql_outputs["q02_net_gmv_by_city"]
    q3 = sql_outputs["q03_night_order_share"].iloc[0]
    q4 = sql_outputs["q04_aov_night_vs_day"]
    q5 = sql_outputs["q05_ontime_pct_night_vs_day"]
    q6 = sql_outputs["q06_contribution_margin_night_vs_day"]
    q7 = sql_outputs["q07_city_most_negative_night_cm"]
    q8 = sql_outputs["q08_night_repeat_rate"].iloc[0]
    q9 = sql_outputs["q09_refund_rate_night_vs_day"]
    q10 = sql_outputs["q10_duplicate_orders_removed"].iloc[0]
    q11 = sql_outputs["q11_raw_utc_rows"].iloc[0]
    q12 = sql_outputs["q12_experiment_lift"]

    q2_str = "; ".join(
        f"#{int(r['city_rank'])} {r['city']}: INR {r['net_gmv_inr']:,.2f}"
        for _, r in q2.iterrows()
    )
    q7_top = q7.iloc[0]
    q12_free = q12[q12["experiment_group"] == "free_delivery"].iloc[0]
    q12_ctrl = q12[q12["experiment_group"] == "control"].iloc[0]

    rows = [
        ("Q1", "Delivered orders after cleaning (16 weeks)", f"{int(q1['delivered_orders_count']):,}", "q01_delivered_orders.sql"),
        ("Q2", "Net GMV by city since launch (ranked)", q2_str, "q02_net_gmv_by_city.sql"),
        ("Q3", "Share of orders since launch that are night (%)", f"{q3['night_order_share_pct']:.4f}% ({int(q3['night_orders']):,} / {int(q3['total_orders_since_launch']):,})", "q03_night_order_share.sql"),
        ("Q4", "Average Order Value (Night vs Day, since launch)", f"Night: INR {q4.iloc[0]['avg_order_value_inr']:,.2f} | Day: INR {q4.iloc[1]['avg_order_value_inr']:,.2f}", "q04_aov_night_vs_day.sql"),
        ("Q5", "On-time % (Night vs Day, since launch)", f"Night: {q5.iloc[0]['on_time_pct']:.4f}% | Day: {q5.iloc[1]['on_time_pct']:.4f}%", "q05_ontime_pct_night_vs_day.sql"),
        ("Q6", "Contribution margin/order (Night vs Day, since launch)", f"Night: INR {q6.iloc[0]['contribution_margin_per_order_inr']:,.2f} | Day: INR {q6.iloc[1]['contribution_margin_per_order_inr']:,.2f}", "q06_contribution_margin_night_vs_day.sql"),
        ("Q7", "City with most negative contribution margin per night order", f"{q7_top['city']} (INR {q7_top['contribution_margin_per_night_order_inr']:,.2f} per night order)", "q07_city_most_negative_night_cm.sql"),
        ("Q8", "Night repeat rate (2+ night orders since launch)", f"{q8['night_repeat_rate_pct']:.4f}% ({int(q8['repeat_night_customers']):,} / {int(q8['customers_with_1plus_night_order']):,})", "q08_night_repeat_rate.sql"),
        ("Q9", "Refund rate (% of GMV, Night vs Day since launch)", f"Night: {q9.iloc[0]['refund_rate_gmv_pct']:.4f}% | Day: {q9.iloc[1]['refund_rate_gmv_pct']:.4f}%", "q09_refund_rate_night_vs_day.sql"),
        ("Q10", "Duplicate order rows removed", f"{int(q10['total_duplicate_order_rows_removed']):,} ({int(q10['exact_duplicate_rows_removed']):,} exact + {int(q10['post_normalization_duplicate_rows_removed']):,} post-norm)", "q10_duplicate_orders_removed.sql"),
        ("Q11", "Raw rows stamped in UTC", f"{int(q11['raw_utc_rows']):,} ({q11['raw_utc_share_pct']:.4f}%)", "q11_raw_utc_rows.sql"),
        ("Q12", "Experiment: night orders/user & % lift", f"free_delivery: {q12_free['night_orders_per_assigned_user']:.6f} | control: {q12_ctrl['night_orders_per_assigned_user']:.6f} | Lift: +{q12_free['pct_lift_vs_control']:.4f}%", "q12_experiment_lift.sql"),
    ]
    return pd.DataFrame(rows, columns=["question_id", "question_summary", "answer", "sql_file"])


def main() -> None:
    """Create zippto.duckdb, run all SQL files, save outputs, and verify with Pandas."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    with duckdb.connect(str(DB_PATH)) as con:
        table_counts = load_duckdb_tables(con)
        sql_outputs = run_all_sql_queries(con)

    ver_df = verify_with_pandas(sql_outputs)
    summary_df = build_summary_table(sql_outputs)

    summary_df.to_csv(RESULTS_DIR / "all_12_answers_summary.csv", index=False)
    ver_df.to_csv(RESULTS_DIR / "sql_vs_pandas_verification.csv", index=False)

    report_lines = [
        "ZIPPTO NIGHT OWL - PHASE 2 DUCKDB & PANDAS VERIFICATION REPORT",
        "=" * 68,
        "",
        "1. DUCKDB TABLES LOADED (zippto.duckdb)",
        *[f"   - {tbl:<24}: {cnt:,} rows" for tbl, cnt in table_counts.items()],
        "",
        "2. ALL 12 BUSINESS ANSWERS",
        *[
            f"   - {r['question_id']:<3} | {r['question_summary']:<56} | {r['answer']}"
            for _, r in summary_df.iterrows()
        ],
        "",
        "3. INDEPENDENT SQL vs PANDAS CROSS-VERIFICATION",
        f"   - Total checks executed : {len(ver_df)}",
        f"   - Checks passed         : {int(ver_df['match'].sum())} / {len(ver_df)}",
        "",
        ver_df.to_string(index=False),
        "",
    ]
    report_text = "\n".join(report_lines)
    (RESULTS_DIR / "verification_report.txt").write_text(report_text, encoding="utf-8")
    print(report_text)


if __name__ == "__main__":
    main()
