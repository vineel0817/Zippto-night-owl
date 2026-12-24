"""Read-only DuckDB data access layer for the Zippto Night Owl dashboard.

All queries connect to ``zippto.duckdb`` in read-only mode and replicate the
exact Phase 2 SQL definitions (UTC->IST timestamps, parent-order refund
attribution, zero-order store-night fixed costs, and full assigned-user
denominators for the experiment).
"""

from __future__ import annotations

from pathlib import Path
import duckdb
import pandas as pd
import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "zippto.duckdb"
RESULTS_DIR = PROJECT_ROOT / "analysis_results"

ALL_CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]


def _get_connection() -> duckdb.DuckDBPyConnection:
    """Open a read-only connection to zippto.duckdb."""
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"DuckDB database not found at {DB_PATH}. Run src/run_sql_analysis.py first."
        )
    return duckdb.connect(str(DB_PATH), read_only=True)


def _normalize_cities(cities: list[str] | None) -> list[str]:
    """Return a non-empty list of valid city names."""
    if not cities:
        return list(ALL_CITIES)
    valid = [c for c in cities if c in ALL_CITIES]
    return valid if valid else list(ALL_CITIES)


def _city_sql_list(cities: list[str]) -> str:
    """Format a safe SQL IN-list from whitelisted city names."""
    return ", ".join(f"'{c}'" for c in cities)


@st.cache_data(show_spinner=False)
def load_phase2_audit_summary() -> dict[str, pd.DataFrame]:
    """Load pre-computed Phase 2 summary and verification CSVs for audit display."""
    return {
        "summary": pd.read_csv(RESULTS_DIR / "all_12_answers_summary.csv"),
        "verification": pd.read_csv(RESULTS_DIR / "sql_vs_pandas_verification.csv"),
    }


@st.cache_data(show_spinner=False)
def get_executive_kpis(cities: list[str]) -> dict[str, float | int]:
    """Compute high-level 16-week and since-launch KPIs for selected cities."""
    selected = _normalize_cities(cities)
    city_in = _city_sql_list(selected)

    with _get_connection() as con:
        all_weeks = con.execute(
            f"""
            SELECT COUNT(*) AS delivered_16w
            FROM orders_delivered
            WHERE city IN ({city_in});
            """
        ).fetchone()

        cancelled_16w = con.execute(
            f"""
            SELECT COUNT(*) AS cancelled_16w
            FROM orders_cancelled
            WHERE city IN ({city_in});
            """
        ).fetchone()

        since_stats = con.execute(
            f"""
            SELECT
                COUNT(*) AS total_since_launch,
                SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
                SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS day_orders
            FROM orders_delivered
            WHERE is_since_launch = TRUE
              AND city IN ({city_in});
            """
        ).fetchone()

        raw_audit = con.execute(
            """
            SELECT
                (SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM raw_orders) AS duplicates_removed,
                (
                    SELECT SUM(CASE WHEN source_system = 'legacy_pos' OR created_at LIKE '%Z' THEN 1 ELSE 0 END)
                    FROM raw_orders
                ) AS raw_utc_rows;
            """
        ).fetchone()

    delivered_16w = int(all_weeks[0])
    cancelled_count = int(cancelled_16w[0])
    total_since = int(since_stats[0])
    night_orders = int(since_stats[1])
    day_orders = int(since_stats[2])
    night_share_pct = (100.0 * night_orders / total_since) if total_since else 0.0
    cancel_rate_pct = (
        100.0 * cancelled_count / (delivered_16w + cancelled_count)
        if (delivered_16w + cancelled_count)
        else 0.0
    )

    return {
        "delivered_16w": delivered_16w,
        "cancelled_16w": cancelled_count,
        "cancel_rate_pct": round(cancel_rate_pct, 4),
        "total_since_launch": total_since,
        "night_orders": night_orders,
        "day_orders": day_orders,
        "night_share_pct": round(night_share_pct, 4),
        "duplicates_removed": int(raw_audit[0]),
        "raw_utc_rows": int(raw_audit[1]),
    }


@st.cache_data(show_spinner=False)
def get_weekly_trend(cities: list[str]) -> pd.DataFrame:
    """Weekly delivered order trend (Weeks 1-16) split by Night vs Day."""
    selected = _normalize_cities(cities)
    city_in = _city_sql_list(selected)

    with _get_connection() as con:
        return con.execute(
            f"""
            SELECT
                DATE_TRUNC('week', CAST(order_date_ist AS DATE)) AS week_start,
                CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (04:00-24:00 IST)' END AS order_period,
                COUNT(*) AS delivered_orders,
                ROUND(SUM(gmv), 2) AS gross_gmv_inr
            FROM orders_delivered
            WHERE city IN ({city_in})
            GROUP BY 1, 2
            ORDER BY 1, 2;
            """
        ).fetchdf()


@st.cache_data(show_spinner=False)
def get_night_vs_day_performance(cities: list[str]) -> pd.DataFrame:
    """Since-launch AOV, on-time %, and order counts for Night vs Day."""
    selected = _normalize_cities(cities)
    city_in = _city_sql_list(selected)

    with _get_connection() as con:
        return con.execute(
            f"""
            SELECT
                CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (04:00-24:00 IST)' END AS order_period,
                is_night,
                COUNT(*) AS delivered_orders,
                ROUND(SUM(gmv), 2) AS total_gmv_inr,
                ROUND(AVG(gmv), 2) AS avg_order_value_inr,
                SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
                ROUND(
                    100.0 * SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) / COUNT(*),
                    4
                ) AS on_time_pct,
                ROUND(AVG(delivered_minutes), 2) AS avg_delivery_minutes
            FROM orders_delivered
            WHERE is_since_launch = TRUE
              AND city IN ({city_in})
            GROUP BY is_night
            ORDER BY is_night DESC;
            """
        ).fetchdf()


@st.cache_data(show_spinner=False)
def get_hourly_profile(cities: list[str]) -> pd.DataFrame:
    """Hourly order volume and rider cost profile since launch (0-23 IST)."""
    selected = _normalize_cities(cities)
    city_in = _city_sql_list(selected)

    with _get_connection() as con:
        return con.execute(
            f"""
            SELECT
                o.order_hour_ist,
                CASE WHEN o.order_hour_ist IN (0, 1, 2, 3) THEN 'Night' ELSE 'Day' END AS order_period,
                COUNT(*) AS delivered_orders,
                ROUND(AVG(o.gmv), 2) AS avg_order_value_inr,
                ROUND(100.0 * SUM(CASE WHEN o.delivered_minutes <= o.promised_minutes THEN 1 ELSE 0 END) / COUNT(*), 2) AS on_time_pct,
                cr.rider_cost_per_order
            FROM orders_delivered o
            JOIN cost_rider_by_hour cr
                ON o.order_hour_ist = cr.hour
            WHERE o.is_since_launch = TRUE
              AND o.city IN ({city_in})
            GROUP BY o.order_hour_ist, cr.rider_cost_per_order
            ORDER BY o.order_hour_ist;
            """
        ).fetchdf()


@st.cache_data(show_spinner=False)
def get_city_net_gmv(cities: list[str]) -> pd.DataFrame:
    """Since-launch Net GMV (gross GMV minus parent-linked refunds) ranked by city."""
    selected = _normalize_cities(cities)
    city_in = _city_sql_list(selected)

    with _get_connection() as con:
        return con.execute(
            f"""
            WITH orders_with_refunds AS (
                SELECT
                    o.order_id,
                    o.city,
                    o.gmv AS gross_gmv,
                    COALESCE(ABS(r.gmv), 0.0) AS refunded_gmv
                FROM orders_delivered o
                LEFT JOIN refunds_cleaned r
                    ON o.order_id = r.base_order_id
                WHERE o.is_since_launch = TRUE
                  AND o.city IN ({city_in})
            ),
            city_summary AS (
                SELECT
                    city,
                    COUNT(*) AS delivered_orders,
                    ROUND(SUM(gross_gmv), 2) AS gross_gmv_inr,
                    ROUND(SUM(refunded_gmv), 2) AS refunded_gmv_inr,
                    ROUND(SUM(gross_gmv - refunded_gmv), 2) AS net_gmv_inr
                FROM orders_with_refunds
                GROUP BY city
            )
            SELECT
                RANK() OVER (ORDER BY net_gmv_inr DESC) AS city_rank,
                city,
                delivered_orders,
                gross_gmv_inr,
                refunded_gmv_inr,
                net_gmv_inr
            FROM city_summary
            ORDER BY city_rank;
            """
        ).fetchdf()


@st.cache_data(show_spinner=False)
def get_contribution_margin_night_vs_day(cities: list[str]) -> pd.DataFrame:
    """Since-launch Contribution Margin per order for Night vs Day (incl. zero-order store-nights)."""
    selected = _normalize_cities(cities)
    city_in = _city_sql_list(selected)

    with _get_connection() as con:
        return con.execute(
            f"""
            WITH launch_dates AS (
                SELECT CAST(gs.d AS DATE) AS night_date
                FROM generate_series(
                    (SELECT MIN(CAST(order_date_ist AS DATE)) FROM orders_delivered WHERE is_since_launch = TRUE),
                    (SELECT MAX(CAST(order_date_ist AS DATE)) FROM orders_delivered WHERE is_since_launch = TRUE),
                    INTERVAL 1 DAY
                ) AS gs(d)
            ),
            night_store_calendar AS (
                SELECT
                    s.store_id,
                    s.city,
                    d.night_date,
                    cp.night_store_cost_per_store_per_night_inr AS store_night_cost
                FROM stores s
                CROSS JOIN launch_dates d
                CROSS JOIN cost_parameters cp
                WHERE s.night_enabled = TRUE
                  AND s.city IN ({city_in})
            ),
            night_store_orders AS (
                SELECT
                    nsc.store_id,
                    nsc.night_date,
                    nsc.store_night_cost,
                    COUNT(o.order_id) AS night_orders_on_store_night
                FROM night_store_calendar nsc
                LEFT JOIN orders_delivered o
                    ON nsc.store_id = o.store_id
                    AND nsc.night_date = CAST(o.order_date_ist AS DATE)
                    AND o.is_since_launch = TRUE
                    AND o.is_night = TRUE
                GROUP BY nsc.store_id, nsc.night_date, nsc.store_night_cost
            ),
            total_night_fixed_cost AS (
                SELECT
                    COUNT(*) AS total_store_nights,
                    SUM(CASE WHEN night_orders_on_store_night = 0 THEN 1 ELSE 0 END) AS zero_order_store_nights,
                    SUM(store_night_cost) AS total_night_store_cost_inr
                FROM night_store_orders
            ),
            order_unit_econ AS (
                SELECT
                    o.is_night,
                    cp.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee AS net_revenue_inr,
                    cr.rider_cost_per_order AS rider_cost_inr,
                    cp.packaging_cost_per_order AS packaging_cost_inr
                FROM orders_delivered o
                CROSS JOIN cost_parameters cp
                JOIN cost_rider_by_hour cr
                    ON o.order_hour_ist = cr.hour
                WHERE o.is_since_launch = TRUE
                  AND o.city IN ({city_in})
            ),
            segment_totals AS (
                SELECT
                    is_night,
                    COUNT(*) AS delivered_orders,
                    SUM(net_revenue_inr) AS total_net_revenue_inr,
                    SUM(rider_cost_inr) AS total_rider_cost_inr,
                    SUM(packaging_cost_inr) AS total_packaging_cost_inr
                FROM order_unit_econ
                GROUP BY is_night
            )
            SELECT
                CASE WHEN s.is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (04:00-24:00 IST)' END AS order_period,
                s.is_night,
                s.delivered_orders,
                ROUND(s.total_net_revenue_inr, 2) AS total_net_revenue_inr,
                ROUND(s.total_rider_cost_inr, 2) AS total_rider_cost_inr,
                ROUND(s.total_packaging_cost_inr, 2) AS total_packaging_cost_inr,
                ROUND(CASE WHEN s.is_night THEN fn.total_night_store_cost_inr ELSE 0.0 END, 2) AS total_night_store_cost_inr,
                CASE WHEN s.is_night THEN fn.total_store_nights ELSE 0 END AS store_nights_billed,
                CASE WHEN s.is_night THEN fn.zero_order_store_nights ELSE 0 END AS zero_order_store_nights,
                ROUND(
                    s.total_net_revenue_inr
                    - s.total_rider_cost_inr
                    - s.total_packaging_cost_inr
                    - (CASE WHEN s.is_night THEN fn.total_night_store_cost_inr ELSE 0.0 END),
                    2
                ) AS total_contribution_margin_inr,
                ROUND(
                    (
                        s.total_net_revenue_inr
                        - s.total_rider_cost_inr
                        - s.total_packaging_cost_inr
                        - (CASE WHEN s.is_night THEN fn.total_night_store_cost_inr ELSE 0.0 END)
                    ) / s.delivered_orders,
                    2
                ) AS contribution_margin_per_order_inr
            FROM segment_totals s
            CROSS JOIN total_night_fixed_cost fn
            ORDER BY s.is_night DESC;
            """
        ).fetchdf()


@st.cache_data(show_spinner=False)
def get_city_night_contribution_margin(cities: list[str]) -> pd.DataFrame:
    """City-level Night Contribution Margin per order since launch."""
    selected = _normalize_cities(cities)
    city_in = _city_sql_list(selected)

    with _get_connection() as con:
        return con.execute(
            f"""
            WITH launch_dates AS (
                SELECT CAST(gs.d AS DATE) AS night_date
                FROM generate_series(
                    (SELECT MIN(CAST(order_date_ist AS DATE)) FROM orders_delivered WHERE is_since_launch = TRUE),
                    (SELECT MAX(CAST(order_date_ist AS DATE)) FROM orders_delivered WHERE is_since_launch = TRUE),
                    INTERVAL 1 DAY
                ) AS gs(d)
            ),
            city_night_store_costs AS (
                SELECT
                    s.city,
                    COUNT(*) AS store_nights_billed,
                    SUM(cp.night_store_cost_per_store_per_night_inr) AS total_night_store_cost_inr
                FROM stores s
                CROSS JOIN launch_dates d
                CROSS JOIN cost_parameters cp
                WHERE s.night_enabled = TRUE
                  AND s.city IN ({city_in})
                GROUP BY s.city
            ),
            city_night_orders AS (
                SELECT
                    o.city,
                    COUNT(*) AS night_orders,
                    SUM(cp.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee) AS total_net_revenue_inr,
                    SUM(cr.rider_cost_per_order) AS total_rider_cost_inr,
                    SUM(cp.packaging_cost_per_order) AS total_packaging_cost_inr
                FROM orders_delivered o
                CROSS JOIN cost_parameters cp
                JOIN cost_rider_by_hour cr
                    ON o.order_hour_ist = cr.hour
                WHERE o.is_since_launch = TRUE
                  AND o.is_night = TRUE
                  AND o.city IN ({city_in})
                GROUP BY o.city
            )
            SELECT
                RANK() OVER (
                    ORDER BY (
                        cno.total_net_revenue_inr
                        - cno.total_rider_cost_inr
                        - cno.total_packaging_cost_inr
                        - cnsc.total_night_store_cost_inr
                    ) / cno.night_orders ASC
                ) AS worst_margin_rank,
                cno.city,
                cno.night_orders,
                cnsc.store_nights_billed,
                ROUND(cno.total_net_revenue_inr, 2) AS total_net_revenue_inr,
                ROUND(cno.total_rider_cost_inr, 2) AS total_rider_cost_inr,
                ROUND(cno.total_packaging_cost_inr, 2) AS total_packaging_cost_inr,
                ROUND(cnsc.total_night_store_cost_inr, 2) AS total_night_store_cost_inr,
                ROUND(
                    cno.total_net_revenue_inr
                    - cno.total_rider_cost_inr
                    - cno.total_packaging_cost_inr
                    - cnsc.total_night_store_cost_inr,
                    2
                ) AS total_contribution_margin_inr,
                ROUND(
                    (
                        cno.total_net_revenue_inr
                        - cno.total_rider_cost_inr
                        - cno.total_packaging_cost_inr
                        - cnsc.total_night_store_cost_inr
                    ) / cno.night_orders,
                    2
                ) AS contribution_margin_per_night_order_inr
            FROM city_night_orders cno
            JOIN city_night_store_costs cnsc
                ON cno.city = cnsc.city
            ORDER BY contribution_margin_per_night_order_inr ASC;
            """
        ).fetchdf()


@st.cache_data(show_spinner=False)
def get_night_repeat_analysis(cities: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Night repeat rate summary and order-count distribution since launch."""
    selected = _normalize_cities(cities)
    city_in = _city_sql_list(selected)

    with _get_connection() as con:
        summary = con.execute(
            f"""
            WITH customer_night_counts AS (
                SELECT customer_id, COUNT(*) AS night_order_count
                FROM orders_delivered
                WHERE is_since_launch = TRUE
                  AND is_night = TRUE
                  AND city IN ({city_in})
                GROUP BY customer_id
            )
            SELECT
                COUNT(*) AS customers_with_1plus_night_order,
                SUM(CASE WHEN night_order_count >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
                ROUND(
                    100.0 * SUM(CASE WHEN night_order_count >= 2 THEN 1 ELSE 0 END) / COUNT(*),
                    4
                ) AS night_repeat_rate_pct
            FROM customer_night_counts;
            """
        ).fetchdf()

        buckets = con.execute(
            f"""
            WITH customer_night_counts AS (
                SELECT customer_id, COUNT(*) AS night_order_count
                FROM orders_delivered
                WHERE is_since_launch = TRUE
                  AND is_night = TRUE
                  AND city IN ({city_in})
                GROUP BY customer_id
            )
            SELECT
                CASE
                    WHEN night_order_count = 1 THEN '1 order (One-time)'
                    WHEN night_order_count = 2 THEN '2 orders'
                    WHEN night_order_count = 3 THEN '3 orders'
                    WHEN night_order_count BETWEEN 4 AND 5 THEN '4-5 orders'
                    ELSE '6+ orders'
                END AS order_bucket,
                CASE
                    WHEN night_order_count = 1 THEN 1
                    WHEN night_order_count = 2 THEN 2
                    WHEN night_order_count = 3 THEN 3
                    WHEN night_order_count BETWEEN 4 AND 5 THEN 4
                    ELSE 5
                END AS sort_order,
                COUNT(*) AS customer_count
            FROM customer_night_counts
            GROUP BY 1, 2
            ORDER BY sort_order;
            """
        ).fetchdf()
    return summary, buckets


@st.cache_data(show_spinner=False)
def get_refund_analysis(cities: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Night vs Day and City-level refund rates (parent-order attributed)."""
    selected = _normalize_cities(cities)
    city_in = _city_sql_list(selected)

    with _get_connection() as con:
        period_df = con.execute(
            f"""
            WITH orders_with_refunds AS (
                SELECT
                    o.order_id,
                    o.is_night,
                    o.gmv AS order_gmv,
                    COALESCE(ABS(r.gmv), 0.0) AS refunded_gmv,
                    CASE WHEN r.order_id IS NOT NULL THEN 1 ELSE 0 END AS is_refunded_order
                FROM orders_delivered o
                LEFT JOIN refunds_cleaned r
                    ON o.order_id = r.base_order_id
                WHERE o.is_since_launch = TRUE
                  AND o.city IN ({city_in})
            )
            SELECT
                CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (04:00-24:00 IST)' END AS order_period,
                is_night,
                COUNT(*) AS delivered_orders,
                SUM(is_refunded_order) AS refunded_orders,
                ROUND(SUM(order_gmv), 2) AS gross_gmv_inr,
                ROUND(SUM(refunded_gmv), 2) AS refunded_gmv_inr,
                ROUND(100.0 * SUM(refunded_gmv) / SUM(order_gmv), 4) AS refund_rate_gmv_pct
            FROM orders_with_refunds
            GROUP BY is_night
            ORDER BY is_night DESC;
            """
        ).fetchdf()

        city_df = con.execute(
            f"""
            WITH orders_with_refunds AS (
                SELECT
                    o.city,
                    o.is_night,
                    o.gmv AS order_gmv,
                    COALESCE(ABS(r.gmv), 0.0) AS refunded_gmv
                FROM orders_delivered o
                LEFT JOIN refunds_cleaned r
                    ON o.order_id = r.base_order_id
                WHERE o.is_since_launch = TRUE
                  AND o.city IN ({city_in})
            )
            SELECT
                city,
                CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (04:00-24:00 IST)' END AS order_period,
                ROUND(SUM(order_gmv), 2) AS gross_gmv_inr,
                ROUND(SUM(refunded_gmv), 2) AS refunded_gmv_inr,
                ROUND(100.0 * SUM(refunded_gmv) / SUM(order_gmv), 4) AS refund_rate_gmv_pct
            FROM orders_with_refunds
            GROUP BY city, is_night
            ORDER BY city, is_night DESC;
            """
        ).fetchdf()
    return period_df, city_df


@st.cache_data(show_spinner=False)
def get_experiment_analysis(cities: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Free-delivery experiment results including all assigned users in denominator."""
    selected = _normalize_cities(cities)
    city_in = _city_sql_list(selected)

    with _get_connection() as con:
        overall_df = con.execute(
            f"""
            WITH post_launch_night_orders AS (
                SELECT
                    customer_id,
                    COUNT(*) AS night_orders
                FROM orders_delivered
                WHERE is_since_launch = TRUE
                  AND is_night = TRUE
                  AND city IN ({city_in})
                GROUP BY customer_id
            ),
            group_metrics AS (
                SELECT
                    e.experiment_group,
                    COUNT(*) AS assigned_users,
                    SUM(CASE WHEN COALESCE(p.night_orders, 0) > 0 THEN 1 ELSE 0 END) AS users_with_night_orders,
                    SUM(COALESCE(p.night_orders, 0)) AS total_night_orders,
                    1.0 * SUM(COALESCE(p.night_orders, 0)) / COUNT(*) AS night_orders_per_assigned_user,
                    100.0 * SUM(CASE WHEN COALESCE(p.night_orders, 0) > 0 THEN 1 ELSE 0 END) / COUNT(*) AS night_ordering_user_pct
                FROM experiment_assignment e
                JOIN customers c
                    ON e.customer_id = c.customer_id
                LEFT JOIN post_launch_night_orders p
                    ON e.customer_id = p.customer_id
                WHERE c.city IN ({city_in})
                GROUP BY e.experiment_group
            ),
            control_baseline AS (
                SELECT night_orders_per_assigned_user AS control_rate
                FROM group_metrics
                WHERE experiment_group = 'control'
            )
            SELECT
                gm.experiment_group,
                gm.assigned_users,
                gm.users_with_night_orders,
                gm.total_night_orders,
                ROUND(gm.night_orders_per_assigned_user, 6) AS night_orders_per_assigned_user,
                ROUND(gm.night_ordering_user_pct, 2) AS night_ordering_user_pct,
                ROUND(
                    100.0 * (gm.night_orders_per_assigned_user - cb.control_rate) / cb.control_rate,
                    4
                ) AS pct_lift_vs_control
            FROM group_metrics gm
            CROSS JOIN control_baseline cb
            ORDER BY gm.experiment_group DESC;
            """
        ).fetchdf()

        by_city_df = con.execute(
            f"""
            WITH post_launch_night_orders AS (
                SELECT
                    customer_id,
                    COUNT(*) AS night_orders
                FROM orders_delivered
                WHERE is_since_launch = TRUE
                  AND is_night = TRUE
                  AND city IN ({city_in})
                GROUP BY customer_id
            ),
            city_group AS (
                SELECT
                    c.city,
                    e.experiment_group,
                    COUNT(*) AS assigned_users,
                    SUM(COALESCE(p.night_orders, 0)) AS total_night_orders,
                    1.0 * SUM(COALESCE(p.night_orders, 0)) / COUNT(*) AS orders_per_user
                FROM experiment_assignment e
                JOIN customers c
                    ON e.customer_id = c.customer_id
                LEFT JOIN post_launch_night_orders p
                    ON e.customer_id = p.customer_id
                WHERE c.city IN ({city_in})
                GROUP BY c.city, e.experiment_group
            )
            SELECT
                city,
                experiment_group,
                assigned_users,
                total_night_orders,
                ROUND(orders_per_user, 4) AS night_orders_per_assigned_user
            FROM city_group
            ORDER BY city, experiment_group DESC;
            """
        ).fetchdf()
    return overall_df, by_city_df
