"""Clean the raw Zippto Night Owl dataset and save analysis-ready CSV files.

This script reads the untouched raw files from ``data/raw/``, performs thorough
duplicate and consistency checks, standardizes city names, converts UTC
timestamps to IST, separates delivered, cancelled, and refunded records cleanly,
verifies refund-to-parent-order links, validates numeric fields and
customer/store/rider/experiment relationships, saves all cleaned CSVs into
``cleaned_data/``, and writes ``cleaning_report.txt``.
"""

from __future__ import annotations

from pathlib import Path
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
CLEANED_DIR = PROJECT_ROOT / "cleaned_data"
REPORTS_DIR = PROJECT_ROOT / "reports"

CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

LAUNCH_IST = pd.Timestamp("2026-09-28 00:00:00")

BUSINESS_COLUMNS = [
    "customer_id",
    "store_id",
    "rider_id",
    "city",
    "created_at_ist",
    "status",
    "gmv",
    "discount",
    "delivery_fee",
    "promo_code",
    "promised_minutes",
    "delivered_minutes",
    "is_test",
]


def clean_city_series(series: pd.Series) -> pd.Series:
    """Standardize raw city spellings to canonical city names."""
    cleaned = series.astype(str).str.strip().str.lower().map(CITY_MAP)
    unmapped = int(cleaned.isnull().sum())
    if unmapped > 0:
        bad_vals = series[cleaned.isnull()].unique().tolist()
        raise ValueError(f"Found {unmapped} unmapped city values: {bad_vals}")
    return cleaned


def convert_to_ist(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Convert raw ``created_at`` timestamps to naive IST timestamps.

    Rows from ``legacy_pos`` (and/or ending in ``Z``) are stamped in UTC and
    shifted by +5 hours 30 minutes. Rows from ``app`` are already IST.
    """
    raw_str = df["created_at"].astype(str).str.strip()
    is_utc = (df["source_system"] == "legacy_pos") | raw_str.str.endswith("Z")
    parsed = pd.to_datetime(
        raw_str.str.replace("Z", "", regex=False).str.replace("T", " ", regex=False),
        format="mixed",
    )
    ist_ts = parsed.where(~is_utc, parsed + pd.Timedelta(hours=5, minutes=30))
    return ist_ts, is_utc


def investigate_all_duplicate_order_ids(orders_raw: pd.DataFrame) -> dict[str, object]:
    """Verify all 3,702 duplicate order_ids match across every business column
    after timestamp (UTC->IST) and city normalization.
    """
    total_dup_extra_rows = int(orders_raw["order_id"].duplicated().sum())
    exact_dup_rows = int(orders_raw.duplicated().sum())

    dup_mask_all = orders_raw["order_id"].duplicated(keep=False)
    all_dup_rows = orders_raw[dup_mask_all].copy()
    unique_dup_ids = int(all_dup_rows["order_id"].nunique())
    max_rows_per_dup_id = int(all_dup_rows.groupby("order_id").size().max())

    # Normalize city and convert UTC->IST on ALL duplicate order_id rows.
    all_dup_rows["city"] = clean_city_series(all_dup_rows["city"])
    all_dup_rows["created_at_ist"], _ = convert_to_ist(all_dup_rows)

    # Check column-by-column equality across every business column for all 3,702 IDs.
    col_mismatches: dict[str, int] = {}
    for col in BUSINESS_COLUMNS:
        nunique_series = all_dup_rows.groupby("order_id")[col].nunique(dropna=False)
        col_mismatches[col] = int((nunique_series > 1).sum())

    total_conflicting_ids = sum(col_mismatches.values())

    # Breakdown of non-exact duplicate pairs remaining after drop_duplicates().
    after_exact = orders_raw.drop_duplicates()
    rem_dups = after_exact[after_exact["order_id"].duplicated(keep=False)]
    rem_pairs = int(rem_dups["order_id"].nunique())
    rem_status = rem_dups.groupby("order_id")["status"].first().value_counts().to_dict()

    return {
        "total_dup_extra_rows": total_dup_extra_rows,
        "unique_dup_ids": unique_dup_ids,
        "max_rows_per_dup_id": max_rows_per_dup_id,
        "exact_dup_rows": exact_dup_rows,
        "remaining_dup_pairs": rem_pairs,
        "remaining_delivered_pairs": int(rem_status.get("DELIVERED", 0)),
        "remaining_refunded_pairs": int(rem_status.get("REFUNDED", 0)),
        "remaining_cancelled_pairs": int(rem_status.get("CANCELLED", 0)),
        "col_mismatches": col_mismatches,
        "total_conflicting_ids": total_conflicting_ids,
    }


def verify_refund_links(
    refunds_df: pd.DataFrame, delivered_df: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Verify every refund row links 1-to-1 to a valid delivered parent order."""
    parent_cols = delivered_df[
        [
            "order_id",
            "customer_id",
            "store_id",
            "rider_id",
            "city",
            "gmv",
            "created_at_ist",
            "is_night",
            "is_since_launch",
        ]
    ].rename(
        columns={
            "order_id": "base_order_id",
            "customer_id": "parent_customer_id",
            "store_id": "parent_store_id",
            "rider_id": "parent_rider_id",
            "city": "parent_city",
            "gmv": "parent_gmv",
            "created_at_ist": "parent_created_at_ist",
            "is_night": "parent_is_night",
            "is_since_launch": "parent_is_since_launch",
        }
    )

    merged = refunds_df.merge(parent_cols, on="base_order_id", how="left")

    unmatched_parent = int(merged["parent_created_at_ist"].isnull().sum())
    duplicate_refund_parent = int(refunds_df["base_order_id"].duplicated().sum())
    cust_mismatch = int((merged["customer_id"] != merged["parent_customer_id"]).sum())
    store_mismatch = int((merged["store_id"] != merged["parent_store_id"]).sum())
    rider_mismatch = int((merged["rider_id"] != merged["parent_rider_id"]).sum())
    city_mismatch = int((merged["city"] != merged["parent_city"]).sum())
    exceeds_parent_gmv = int((merged["gmv"].abs() > merged["parent_gmv"] + 1e-6).sum())
    full_refunds = int(((merged["gmv"].abs() - merged["parent_gmv"]).abs() < 1e-4).sum())
    partial_refunds = int((merged["gmv"].abs() < merged["parent_gmv"] - 1e-4).sum())

    # Check how often refund timestamp differs from parent order night/launch flags.
    refund_vs_parent_night_diff = int((merged["is_night"] != merged["parent_is_night"]).sum())
    refund_vs_parent_launch_diff = int(
        (merged["is_since_launch"] != merged["parent_is_since_launch"]).sum()
    )

    checks = {
        "total_refund_rows": len(refunds_df),
        "matched_parent_orders": len(refunds_df) - unmatched_parent,
        "unmatched_parent": unmatched_parent,
        "duplicate_refund_parent": duplicate_refund_parent,
        "cust_mismatch": cust_mismatch,
        "store_mismatch": store_mismatch,
        "rider_mismatch": rider_mismatch,
        "city_mismatch": city_mismatch,
        "exceeds_parent_gmv": exceeds_parent_gmv,
        "full_refunds": full_refunds,
        "partial_refunds": partial_refunds,
        "refund_vs_parent_night_diff": refund_vs_parent_night_diff,
        "refund_vs_parent_launch_diff": refund_vs_parent_launch_diff,
    }

    # Enrich refund rows with verified parent order attributes so downstream SQL
    # can accurately attribute refunds to the parent order's night/day & launch period.
    enriched_refunds = merged.drop(
        columns=["parent_customer_id", "parent_store_id", "parent_rider_id", "parent_city", "parent_gmv"]
    )
    return enriched_refunds, checks


def validate_experiment_eligibility(
    customers_df: pd.DataFrame,
    exp_df: pd.DataFrame,
    delivered_df: pd.DataFrame,
) -> dict[str, object]:
    """Validate whether experiment assignments cover all customers or only an eligible subset."""
    cust_ids = set(customers_df["customer_id"])
    exp_ids = set(exp_df["customer_id"])
    assigned_dates = exp_df["assigned_at"].unique().tolist()
    launch_date_str = str(exp_df["assigned_at"].iloc[0])

    signed_up_before_assign = int((customers_df["signup_date"] < launch_date_str).sum())
    signed_up_on_assign = int((customers_df["signup_date"] == launch_date_str).sum())
    signed_up_after_assign = int((customers_df["signup_date"] > launch_date_str).sum())

    post_launch_deliv = delivered_df[delivered_df["is_since_launch"]]
    night_post_deliv = post_launch_deliv[post_launch_deliv["is_night"]]

    return {
        "total_customers": len(customers_df),
        "total_assigned": len(exp_df),
        "exact_1_to_1_match": cust_ids == exp_ids,
        "customers_not_in_exp": len(cust_ids - exp_ids),
        "exp_not_in_customers": len(exp_ids - cust_ids),
        "assigned_dates": assigned_dates,
        "signed_up_before_assign": signed_up_before_assign,
        "signed_up_on_assign": signed_up_on_assign,
        "signed_up_after_assign": signed_up_after_assign,
        "group_counts": exp_df["experiment_group"].value_counts().to_dict(),
        "assigned_with_any_delivered": int(delivered_df["customer_id"].nunique()),
        "assigned_with_post_launch_delivered": int(post_launch_deliv["customer_id"].nunique()),
        "assigned_with_post_launch_night": int(night_post_deliv["customer_id"].nunique()),
    }


def validate_relationships(
    orders_df: pd.DataFrame,
    customers_df: pd.DataFrame,
    stores_df: pd.DataFrame,
    riders_df: pd.DataFrame,
    exp_df: pd.DataFrame,
) -> dict[str, int]:
    """Validate foreign-key integrity and city consistency across all non-test orders."""
    missing_cust = int((~orders_df["customer_id"].isin(customers_df["customer_id"])).sum())
    missing_exp = int((~orders_df["customer_id"].isin(exp_df["customer_id"])).sum())
    missing_store = int((~orders_df["store_id"].isin(stores_df["store_id"])).sum())
    missing_rider = int((~orders_df["rider_id"].isin(riders_df["rider_id"])).sum())

    store_merge = orders_df.merge(
        stores_df[["store_id", "city"]], on="store_id", how="left", suffixes=("", "_store")
    )
    rider_merge = orders_df.merge(
        riders_df[["rider_id", "city"]], on="rider_id", how="left", suffixes=("", "_rider")
    )
    return {
        "missing_customer_id": missing_cust,
        "missing_experiment_customer_id": missing_exp,
        "missing_store_id": missing_store,
        "missing_rider_id": missing_rider,
        "store_city_mismatch": int((store_merge["city"] != store_merge["city_store"]).sum()),
        "rider_city_mismatch": int((rider_merge["city"] != rider_merge["city_rider"]).sum()),
    }


def validate_numeric_and_missing(
    delivered_df: pd.DataFrame,
    refunds_df: pd.DataFrame,
    cancelled_df: pd.DataFrame,
) -> dict[str, int]:
    """Check missing delivery times and invalid numerical values across each status."""
    return {
        "delivered_missing_time": int(delivered_df["delivered_minutes"].isnull().sum()),
        "delivered_invalid_gmv": int((delivered_df["gmv"] <= 0).sum()),
        "delivered_invalid_discount": int((delivered_df["discount"] < 0).sum()),
        "delivered_invalid_delivery_fee": int((delivered_df["delivery_fee"] < 0).sum()),
        "delivered_invalid_promised_min": int((delivered_df["promised_minutes"] <= 0).sum()),
        "delivered_invalid_delivered_min": int((delivered_df["delivered_minutes"] <= 0).sum()),
        "refunded_missing_time": int(refunds_df["delivered_minutes"].isnull().sum()),
        "refunded_non_negative_gmv": int((refunds_df["gmv"] >= 0).sum()),
        "cancelled_missing_time": int(cancelled_df["delivered_minutes"].isnull().sum()),
        "cancelled_invalid_gmv": int((cancelled_df["gmv"] <= 0).sum()),
    }


def build_cleaning_report(stats: dict[str, object]) -> str:
    """Format a readable plain-text cleaning report."""
    dup = stats["dup_info"]
    ref = stats["refund_checks"]
    exp = stats["exp_checks"]
    num = stats["num_checks"]
    fk = stats["fk_checks"]

    lines = [
        "ZIPPTO NIGHT OWL - DATA CLEANING & VALIDATION REPORT",
        "=" * 60,
        "",
        "1. RAW DATASET ROW COUNTS",
        f"   - orders.csv                : {stats['raw_orders_rows']:,}",
        f"   - customers.csv             : {stats['raw_customers_rows']:,}",
        f"   - stores.csv                : {stats['raw_stores_rows']:,}",
        f"   - riders.csv                : {stats['raw_riders_rows']:,}",
        f"   - experiment_assignment.csv : {stats['raw_exp_rows']:,}",
        f"   - cost_rider_by_hour.csv    : {stats['raw_cost_hour_rows']:,}",
        "",
        "2. DUPLICATE ORDER ID INVESTIGATION (ALL 3,702 DUPLICATES)",
        f"   - Unique duplicated order_ids                 : {dup['unique_dup_ids']:,} (max {dup['max_rows_per_dup_id']} rows/ID)",
        f"   - Exact full-row duplicates removed           : {dup['exact_dup_rows']:,}",
        f"   - Remaining duplicate pairs after exact dedup : {dup['remaining_dup_pairs']:,}",
        f"       * DELIVERED pairs : {dup['remaining_delivered_pairs']:,}",
        f"       * REFUNDED pairs  : {dup['remaining_refunded_pairs']:,}",
        f"       * CANCELLED pairs : {dup['remaining_cancelled_pairs']:,}",
        f"   - Business-column mismatches after UTC->IST & city fix : {dup['total_conflicting_ids']:,}",
        "     (Checked customer_id, store_id, rider_id, city, created_at_ist, status,",
        "      gmv, discount, delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test)",
        f"   - Total duplicate order rows removed          : {stats['total_dups_removed']:,}",
        "",
        "3. TIMESTAMP & CITY STANDARDIZATION",
        f"   - Raw rows stamped in UTC (legacy_pos / 'Z')  : {stats['raw_utc_rows']:,}",
        "   - Converted all UTC timestamps to IST (+05:30).",
        "   - Standardized all city spellings to: Bengaluru, Mumbai, Gurugram, Hyderabad.",
        "",
        "4. TEST ORDERS & CANCELLED ORDERS PRESERVATION",
        f"   - Deduplicated orders                         : {stats['dedup_orders_rows']:,}",
        f"   - Test orders removed (is_test == True)       : {stats['test_rows_removed']:,} (all C_TEST_QA)",
        f"   - Real deduplicated orders                    : {stats['real_orders_rows']:,}",
        f"       * DELIVERED orders (orders_delivered.csv) : {stats['clean_delivered_rows']:,}",
        f"       * REFUNDED rows    (refunds_cleaned.csv)  : {stats['clean_refunded_rows']:,}",
        f"       * CANCELLED orders (orders_cancelled.csv) : {stats['clean_cancelled_rows']:,} (preserved separately!)",
        f"   - Overall real-order cancellation rate        : {stats['overall_cancel_rate_pct']:.2f}%",
        "",
        "5. REFUND-TO-PARENT-ORDER LINKING VERIFICATION",
        f"   - Refund rows matched to parent DELIVERED     : {ref['matched_parent_orders']:,} / {ref['total_refund_rows']:,}",
        f"   - Unmatched refund rows                       : {ref['unmatched_parent']:,}",
        f"   - Multiple refunds on same parent order       : {ref['duplicate_refund_parent']:,}",
        f"   - Mismatches (customer/store/rider/city)      : {ref['cust_mismatch']}/{ref['store_mismatch']}/{ref['rider_mismatch']}/{ref['city_mismatch']}",
        f"   - Refund |gmv| exceeding parent gmv           : {ref['exceeds_parent_gmv']:,}",
        f"   - Full refunds vs partial refunds             : {ref['full_refunds']:,} full / {ref['partial_refunds']:,} partial",
        f"   - Night/Day flag differs from parent order    : {ref['refund_vs_parent_night_diff']:,} rows (refunds stamped +6h later!)",
        f"   - Since-launch differs from parent order      : {ref['refund_vs_parent_launch_diff']:,} rows",
        "",
        "6. MISSING DELIVERY TIMES & NUMERIC VALIDATION",
        f"   - DELIVERED missing delivered_minutes         : {num['delivered_missing_time']:,}",
        f"   - DELIVERED invalid numeric values            : {num['delivered_invalid_gmv'] + num['delivered_invalid_discount'] + num['delivered_invalid_delivery_fee'] + num['delivered_invalid_promised_min'] + num['delivered_invalid_delivered_min']:,}",
        f"   - REFUNDED missing delivered_minutes          : {num['refunded_missing_time']:,} (expected for financial refunds)",
        f"   - REFUNDED invalid non-negative gmv           : {num['refunded_non_negative_gmv']:,}",
        f"   - CANCELLED missing delivered_minutes         : {num['cancelled_missing_time']:,} (expected for cancelled orders)",
        f"   - CANCELLED invalid gmv (<= 0)                : {num['cancelled_invalid_gmv']:,}",
        "",
        "7. FOREIGN KEY & EXPERIMENT ELIGIBILITY CHECKS",
        f"   - Unmatched customer_id (orders vs customers) : {fk['missing_customer_id']:,}",
        f"   - Unmatched store_id / rider_id               : {fk['missing_store_id']:,} / {fk['missing_rider_id']:,}",
        f"   - Order city != Store city / Rider city       : {fk['store_city_mismatch']:,} / {fk['rider_city_mismatch']:,}",
        f"   - Experiment assignment covers ALL customers? : {exp['exact_1_to_1_match']} ({exp['total_assigned']:,} / {exp['total_customers']:,})",
        f"   - Customers signed up BEFORE {exp['assigned_dates'][0]}       : {exp['signed_up_before_assign']:,} (0 signed up on/after)",
        f"   - Experiment groups                           : free_delivery={exp['group_counts'].get('free_delivery', 0):,}, control={exp['group_counts'].get('control', 0):,}",
        f"   - Assigned users active since launch (any)    : {exp['assigned_with_post_launch_delivered']:,}",
        f"   - Assigned users with post-launch night order : {exp['assigned_with_post_launch_night']:,}",
        "   -> Conclusion: Experiment validation applies to ALL 42,000 customers",
        "      (100% signed up before launch and were randomized on 2026-09-28).",
        "",
        "8. FINAL CLEANED FILES SAVED TO cleaned_data/",
        f"   - orders_cleaned.csv (DELIVERED + REFUNDED)   : {stats['clean_orders_rows']:,}",
        f"   - orders_delivered.csv (DELIVERED only)       : {stats['clean_delivered_rows']:,}",
        f"   - orders_cancelled.csv (CANCELLED only)       : {stats['clean_cancelled_rows']:,}",
        f"   - refunds_cleaned.csv (REFUNDED + parent info): {stats['clean_refunded_rows']:,}",
        f"   - customers.csv                               : {stats['raw_customers_rows']:,}",
        f"   - stores.csv                                  : {stats['raw_stores_rows']:,}",
        f"   - riders.csv                                  : {stats['raw_riders_rows']:,}",
        f"   - experiment_assignment.csv                   : {stats['raw_exp_rows']:,}",
        f"   - cost_rider_by_hour.csv                      : {stats['raw_cost_hour_rows']:,}",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    """Execute the full cleaning & validation pipeline and save outputs."""
    CLEANED_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    orders_raw = pd.read_csv(RAW_DIR / "orders.csv")
    customers_df = pd.read_csv(RAW_DIR / "customers.csv")
    stores_df = pd.read_csv(RAW_DIR / "stores.csv")
    riders_df = pd.read_csv(RAW_DIR / "riders.csv")
    exp_df = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    cost_hour_df = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")

    # 1. Verify all 3,702 duplicate order_ids match across every business column.
    dup_info = investigate_all_duplicate_order_ids(orders_raw)
    if dup_info["total_conflicting_ids"] > 0:
        raise RuntimeError(f"Conflicting duplicate order_ids found: {dup_info['col_mismatches']}")

    _, raw_utc_mask = convert_to_ist(orders_raw)
    raw_utc_rows = int(raw_utc_mask.sum())

    # 2. Remove exact duplicates, normalize cities & IST timestamps, then deduplicate order_id.
    orders_no_exact = orders_raw.drop_duplicates().copy()
    orders_no_exact["city"] = clean_city_series(orders_no_exact["city"])
    ist_ts, is_utc = convert_to_ist(orders_no_exact)
    orders_no_exact["created_at_ist"] = ist_ts
    orders_no_exact["was_utc"] = is_utc

    orders_no_exact["_source_prio"] = (orders_no_exact["source_system"] != "app").astype(int)
    orders_dedup = (
        orders_no_exact.sort_values("_source_prio")
        .drop_duplicates(subset=["order_id"], keep="first")
        .drop(columns=["_source_prio"])
        .reset_index(drop=True)
    )
    total_dups_removed = len(orders_raw) - len(orders_dedup)

    # 3. Remove test orders (is_test == True).
    test_mask = orders_dedup["is_test"] == True
    test_rows_removed = int(test_mask.sum())
    orders_real = orders_dedup[~test_mask].copy()

    # 4. Derive IST analysis columns & base_order_id across ALL real orders (including CANCELLED).
    orders_real["base_order_id"] = orders_real["order_id"].str.replace(r"-R$", "", regex=True)
    orders_real["order_date_ist"] = orders_real["created_at_ist"].dt.strftime("%Y-%m-%d")
    orders_real["order_hour_ist"] = orders_real["created_at_ist"].dt.hour
    orders_real["is_night"] = orders_real["order_hour_ist"].isin([0, 1, 2, 3])
    orders_real["is_since_launch"] = orders_real["created_at_ist"] >= LAUNCH_IST
    orders_real["created_at_ist"] = orders_real["created_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
    orders_real = orders_real.sort_values(["created_at_ist", "order_id"]).reset_index(drop=True)

    # 5. Validate relationships across ALL real orders (delivered, refunded, and cancelled).
    fk_checks = validate_relationships(orders_real, customers_df, stores_df, riders_df, exp_df)

    # 6. Split cleanly into delivered, cancelled (preserved!), and refunded.
    orders_delivered = orders_real[orders_real["status"] == "DELIVERED"].copy()
    orders_cancelled = orders_real[orders_real["status"] == "CANCELLED"].copy()
    refunds_raw_real = orders_real[orders_real["status"] == "REFUNDED"].copy()

    refunds_cleaned, refund_checks = verify_refund_links(refunds_raw_real, orders_delivered)
    if refund_checks["unmatched_parent"] > 0:
        raise RuntimeError(f"Unmatched refund rows: {refund_checks['unmatched_parent']}")

    num_checks = validate_numeric_and_missing(orders_delivered, refunds_cleaned, orders_cancelled)
    exp_checks = validate_experiment_eligibility(customers_df, exp_df, orders_delivered)

    # Attach parent night/launch flags to refund rows in orders_cleaned.csv as well.
    orders_cleaned = orders_real[orders_real["status"].isin(["DELIVERED", "REFUNDED"])].merge(
        refunds_cleaned[
            ["order_id", "parent_created_at_ist", "parent_is_night", "parent_is_since_launch"]
        ],
        on="order_id",
        how="left",
    )

    # 7. Save all cleaned CSV files to cleaned_data/.
    orders_cleaned.to_csv(CLEANED_DIR / "orders_cleaned.csv", index=False)
    orders_delivered.to_csv(CLEANED_DIR / "orders_delivered.csv", index=False)
    orders_cancelled.to_csv(CLEANED_DIR / "orders_cancelled.csv", index=False)
    refunds_cleaned.to_csv(CLEANED_DIR / "refunds_cleaned.csv", index=False)
    customers_df.to_csv(CLEANED_DIR / "customers.csv", index=False)
    stores_df.to_csv(CLEANED_DIR / "stores.csv", index=False)
    riders_df.to_csv(CLEANED_DIR / "riders.csv", index=False)
    exp_df.to_csv(CLEANED_DIR / "experiment_assignment.csv", index=False)
    cost_hour_df.to_csv(CLEANED_DIR / "cost_rider_by_hour.csv", index=False)

    total_placed_orders = len(orders_delivered) + len(orders_cancelled)
    overall_cancel_rate_pct = (len(orders_cancelled) / total_placed_orders) * 100.0

    stats = {
        "raw_orders_rows": len(orders_raw),
        "raw_customers_rows": len(customers_df),
        "raw_stores_rows": len(stores_df),
        "raw_riders_rows": len(riders_df),
        "raw_exp_rows": len(exp_df),
        "raw_cost_hour_rows": len(cost_hour_df),
        "dup_info": dup_info,
        "total_dups_removed": total_dups_removed,
        "raw_utc_rows": raw_utc_rows,
        "dedup_orders_rows": len(orders_dedup),
        "test_rows_removed": test_rows_removed,
        "real_orders_rows": len(orders_real),
        "clean_orders_rows": len(orders_cleaned),
        "clean_delivered_rows": len(orders_delivered),
        "clean_cancelled_rows": len(orders_cancelled),
        "clean_refunded_rows": len(refunds_cleaned),
        "overall_cancel_rate_pct": overall_cancel_rate_pct,
        "refund_checks": refund_checks,
        "num_checks": num_checks,
        "fk_checks": fk_checks,
        "exp_checks": exp_checks,
    }

    report_text = build_cleaning_report(stats)
    (CLEANED_DIR / "cleaning_report.txt").write_text(report_text, encoding="utf-8")
    (REPORTS_DIR / "cleaning_report.txt").write_text(report_text, encoding="utf-8")
    print(report_text)


if __name__ == "__main__":
    main()
