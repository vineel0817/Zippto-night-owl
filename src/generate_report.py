"""Generate the Phase 4A Final Business Report (Markdown, answer_table.csv, and PDF).

Reads directly from ``sql/``, ``analysis_results/``, ``reports/cleaning_report.txt``,
and ``zippto.duckdb`` (read-only) without modifying any raw, cleaned, SQL,
database, or dashboard files.
"""

from __future__ import annotations

import html
import subprocess
import tempfile
from pathlib import Path
import duckdb
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = PROJECT_ROOT / "sql"
RESULTS_DIR = PROJECT_ROOT / "analysis_results"
REPORTS_DIR = PROJECT_ROOT / "reports"
DB_PATH = PROJECT_ROOT / "zippto.duckdb"

CHROME_PATHS = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
]

QUESTIONS_TEXT = {
    "Q1": "How many delivered orders are there after cleaning (all 16 weeks)?",
    "Q2": "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
    "Q3": "What share of orders since launch are night orders (%)?",
    "Q4": "What is the average order value (GMV) of night orders and of day orders since launch?",
    "Q5": "What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?",
    "Q6": "What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)?",
    "Q7": "Which city has the most negative contribution margin per night order?",
    "Q8": "What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?",
    "Q9": "What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?",
    "Q10": "How many duplicate order rows did you remove?",
    "Q11": "How many raw rows have timestamps stamped in UTC?",
    "Q12": "Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?",
}


def fetch_supporting_unit_economics() -> dict[str, pd.DataFrame]:
    """Run read-only analytical queries on zippto.duckdb for unit economics & city density."""
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        unit_econ = con.execute(
            """
            SELECT
                CASE WHEN o.is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (04:00-24:00 IST)' END AS period,
                COUNT(*) AS orders,
                ROUND(AVG(o.gmv), 2) AS avg_gmv,
                ROUND(AVG(o.discount), 2) AS avg_discount,
                ROUND(AVG(o.delivery_fee), 2) AS avg_delivery_fee,
                ROUND(AVG(0.22 * (o.gmv - o.discount) + o.delivery_fee), 2) AS avg_net_rev,
                ROUND(AVG(cr.rider_cost_per_order), 2) AS avg_rider_cost,
                7.0 AS pkg_cost
            FROM orders_delivered o
            JOIN cost_rider_by_hour cr ON o.order_hour_ist = cr.hour
            WHERE o.is_since_launch = TRUE
            GROUP BY o.is_night
            ORDER BY o.is_night DESC;
            """
        ).fetchdf()

        city_density = con.execute(
            """
            SELECT
                o.city,
                COUNT(*) AS night_orders,
                ROUND(COUNT(*) / 224.0, 2) AS orders_per_store_night,
                ROUND(AVG(o.gmv), 2) AS night_aov,
                ROUND(AVG(o.discount), 2) AS avg_discount,
                ROUND(AVG(o.delivery_fee), 2) AS avg_delivery_fee,
                ROUND(AVG(0.22 * (o.gmv - o.discount) + o.delivery_fee), 2) AS net_rev_per_order,
                ROUND(515200.0 / COUNT(*), 2) AS fixed_store_cost_per_order,
                ROUND(100.0 * SUM(CASE WHEN o.delivered_minutes <= o.promised_minutes THEN 1 ELSE 0 END) / COUNT(*), 2) AS on_time_pct,
                ROUND(100.0 * SUM(COALESCE(ABS(r.gmv), 0.0)) / SUM(o.gmv), 2) AS refund_rate_pct
            FROM orders_delivered o
            LEFT JOIN refunds_cleaned r ON o.order_id = r.base_order_id
            WHERE o.is_since_launch = TRUE AND o.is_night = TRUE
            GROUP BY o.city
            ORDER BY orders_per_store_night ASC;
            """
        ).fetchdf()

        exp_econ = con.execute(
            """
            SELECT
                e.experiment_group,
                COUNT(*) AS night_orders,
                ROUND(AVG(o.gmv), 2) AS avg_gmv,
                ROUND(AVG(o.delivery_fee), 2) AS avg_delivery_fee,
                ROUND(AVG(0.22 * (o.gmv - o.discount) + o.delivery_fee - cr.rider_cost_per_order - 7.0), 2) AS var_cm_per_order
            FROM orders_delivered o
            JOIN experiment_assignment e ON o.customer_id = e.customer_id
            JOIN cost_rider_by_hour cr ON o.order_hour_ist = cr.hour
            WHERE o.is_since_launch = TRUE AND o.is_night = TRUE
            GROUP BY e.experiment_group
            ORDER BY e.experiment_group DESC;
            """
        ).fetchdf()

        cancel_stats = con.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM orders_delivered) AS delivered_all,
                (SELECT COUNT(*) FROM orders_cancelled) AS cancelled_all,
                (SELECT COUNT(*) FROM orders_delivered WHERE is_since_launch = TRUE AND is_night = TRUE) AS deliv_night,
                (SELECT COUNT(*) FROM orders_cancelled WHERE is_since_launch = TRUE AND is_night = TRUE) AS cancel_night,
                (SELECT COUNT(*) FROM orders_delivered WHERE is_since_launch = TRUE AND is_night = FALSE) AS deliv_day,
                (SELECT COUNT(*) FROM orders_cancelled WHERE is_since_launch = TRUE AND is_night = FALSE) AS cancel_day;
            """
        ).fetchdf()

    return {
        "unit_econ": unit_econ,
        "city_density": city_density,
        "exp_econ": exp_econ,
        "cancel_stats": cancel_stats,
    }


def build_answer_table(summary_df: pd.DataFrame) -> pd.DataFrame:
    """Create the official answer table combining all 12 questions, answers, and exact SQL."""
    rows = []
    for _, row in summary_df.iterrows():
        q_id = str(row["question_id"])
        sql_file = str(row["sql_file"])
        sql_text = (SQL_DIR / sql_file).read_text(encoding="utf-8").strip()
        rows.append(
            {
                "question_id": q_id,
                "business_question": QUESTIONS_TEXT[q_id],
                "final_answer": str(row["answer"]).replace("INR ", "₹"),
                "sql_file": f"sql/{sql_file}",
                "sql_query": sql_text,
            }
        )
    return pd.DataFrame(rows)


def build_markdown_report(
    answer_df: pd.DataFrame,
    ver_df: pd.DataFrame,
    q2_df: pd.DataFrame,
    q6_df: pd.DataFrame,
    q7_df: pd.DataFrame,
    q9_df: pd.DataFrame,
    q12_df: pd.DataFrame,
    extra: dict[str, pd.DataFrame],
) -> str:
    """Build the comprehensive Markdown business report."""
    ue = extra["unit_econ"]
    ue_night = ue.iloc[0]
    ue_day = ue.iloc[1]
    cd = extra["city_density"]
    ee = extra["exp_econ"]
    ee_free = ee[ee["experiment_group"] == "free_delivery"].iloc[0]
    ee_ctrl = ee[ee["experiment_group"] == "control"].iloc[0]
    cs = extra["cancel_stats"].iloc[0]

    night_var_cm = float(ue_night["avg_net_rev"]) - float(ue_night["avg_rider_cost"]) - 7.0
    night_fixed_per_order = float(q6_df.iloc[0]["total_night_store_cost_inr"]) / int(q6_df.iloc[0]["delivered_orders"])
    breakeven_current = 2300.0 / night_var_cm
    breakeven_paid_fee = 2300.0 / float(ee_ctrl["var_cm_per_order"])
    free_total_var_cm = int(ee_free["night_orders"]) * float(ee_free["var_cm_per_order"])
    ctrl_total_var_cm = int(ee_ctrl["night_orders"]) * float(ee_ctrl["var_cm_per_order"])

    overall_cancel_pct = 100.0 * int(cs["cancelled_all"]) / (int(cs["delivered_all"]) + int(cs["cancelled_all"]))
    night_cancel_pct = 100.0 * int(cs["cancel_night"]) / (int(cs["deliv_night"]) + int(cs["cancel_night"]))
    day_cancel_pct = 100.0 * int(cs["cancel_day"]) / (int(cs["deliv_day"]) + int(cs["cancel_day"]))

    lines: list[str] = [
        "# Zippto Night Owl — Night Delivery Profitability Analysis",
        "**Final Business Report | India AI Open, Round 2 — Data Analyst (Build)**",
        "",
        "---",
        "",
        "## 1. Executive Summary",
        "",
        "Zippto launched **Night Owl** (`00:00–04:00 IST`) across 16 night-enabled dark stores (4 per city in Bengaluru, Mumbai, Gurugram, and Hyderabad) on **28 September 2026**. Across 16 weeks (`2026-08-03` to `2026-11-22 IST`), we cleaned **340,249** raw order rows into **316,981** delivered orders, **10,005** parent-linked refund rows, and **8,661** cancelled orders, and answered all 12 competition questions in DuckDB SQL with **22/22 independent Pandas verification checks passing**.",
        "",
        "### Core Verdict: Strong Product-Market Fit, Negative Unit Economics",
        "- **Customers love Night Owl:** Night orders account for **16.89%** (`29,343 / 173,726`) of all post-launch orders, achieve **80.31%** on-time delivery (vs. **66.58%** in the day), and drive an exceptional **85.72%** repeat rate (`7,687 / 8,968` night customers ordered 2+ times).",
        "- **But every night order loses money:** Night orders post a contribution margin of **-₹21.52 per order** (**-₹631,513.43** total loss over 8 weeks) compared to **+₹97.17 per order** (**+₹14,030,313.76** total profit) during daytime hours.",
        "- **Worst-performing city:** **Hyderabad** loses **-₹52.14 per night order** (`-₹263,896.17` total), closely followed by **Gurugram** (`-₹50.65`), whereas **Mumbai** (`-₹9.41`) and **Bengaluru** (`-₹1.77`) are near breakeven.",
        "- **The Free-Delivery Paradox:** The `free_delivery` experiment successfully lifted night orders per assigned user by **+14.86%** (`0.7467` vs. `0.6501`), **but destroyed margin** by waiving the ₹25 delivery fee without raising basket size (`₹475.54` vs. `₹474.54`).",
        "",
        "---",
        "",
        "## 2. Official 12-Question Answer Table (With Exact SQL Queries)",
        "",
        "| # | Business Question | Verified Answer | SQL File |",
        "|---|---|---|---|",
    ]

    for _, r in answer_df.iterrows():
        lines.append(
            f"| **{r['question_id']}** | {r['business_question']} | {r['final_answer']} | `{r['sql_file']}` |"
        )

    lines.extend(["", "### Exact DuckDB SQL Queries & Detailed Outputs", ""])

    for _, r in answer_df.iterrows():
        lines.extend(
            [
                f"#### {r['question_id']}. {r['business_question']}",
                f"- **Verified Answer:** {r['final_answer']}",
                f"- **Source File:** `{r['sql_file']}`",
                "",
                "```sql",
                r["sql_query"],
                "```",
                "",
            ]
        )

    lines.extend(
        [
            "---",
            "",
            "## 3. Night Owl Profitability & Unit Economics Deep-Dive",
            "",
            "### 3.1 Night vs. Day Unit Economics (Per Delivered Order Since Launch)",
            "",
            "Per `cost_sheet.json` (`22%` gross margin on `GMV - discount` plus `delivery_fee`, minus hourly rider payout and `₹7.00` packaging, minus `₹2,300/night` per night-enabled store):",
            "",
            "| Component (per order) | Night (00:00–04:00 IST) | Day (04:00–24:00 IST) | Night vs. Day Gap |",
            "|---|---:|---:|---:|",
            f"| Delivered Orders (Since Launch) | {int(ue_night['orders']):,} | {int(ue_day['orders']):,} | — |",
            f"| Average Order Value (GMV) | ₹{ue_night['avg_gmv']:,.2f} | ₹{ue_day['avg_gmv']:,.2f} | -₹{ue_day['avg_gmv'] - ue_night['avg_gmv']:,.2f} |",
            f"| Average Discount | ₹{ue_night['avg_discount']:,.2f} | ₹{ue_day['avg_discount']:,.2f} | -₹{ue_day['avg_discount'] - ue_night['avg_discount']:,.2f} |",
            f"| Average Delivery Fee Collected | ₹{ue_night['avg_delivery_fee']:,.2f} | ₹{ue_day['avg_delivery_fee']:,.2f} | -₹{ue_day['avg_delivery_fee'] - ue_night['avg_delivery_fee']:,.2f} |",
            f"| **Net Revenue per Order** | **₹{ue_night['avg_net_rev']:,.2f}** | **₹{ue_day['avg_net_rev']:,.2f}** | **-₹{ue_day['avg_net_rev'] - ue_night['avg_net_rev']:,.2f}** |",
            f"| Rider Cost per Order | -₹{ue_night['avg_rider_cost']:,.2f} | -₹{ue_day['avg_rider_cost']:,.2f} | -₹{ue_night['avg_rider_cost'] - ue_day['avg_rider_cost']:,.2f} |",
            "| Packaging Cost per Order | -₹7.00 | -₹7.00 | ₹0.00 |",
            f"| **Variable Margin (Before Store Fixed Cost)** | **+₹{night_var_cm:,.2f}** | **+₹{q6_df.iloc[1]['contribution_margin_per_order_inr']:,.2f}** | **-₹{float(q6_df.iloc[1]['contribution_margin_per_order_inr']) - night_var_cm:,.2f}** |",
            f"| Fixed Night Store Cost (`896 × ₹2,300`) | -₹{night_fixed_per_order:,.2f} | ₹0.00 | -₹{night_fixed_per_order:,.2f} |",
            f"| **Contribution Margin per Order** | **-₹{abs(float(q6_df.iloc[0]['contribution_margin_per_order_inr'])):,.2f}** | **+₹{float(q6_df.iloc[1]['contribution_margin_per_order_inr']):,.2f}** | **-₹{float(q6_df.iloc[1]['contribution_margin_per_order_inr']) - float(q6_df.iloc[0]['contribution_margin_per_order_inr']):,.2f}** |",
            "",
            "### 3.2 Why Are Night Margins Negative?",
            "1. **Fixed Dark-Store Overhead Spread Over Insufficient Volume (`-₹70.23/order`):** Keeping 16 dark stores staffed from `00:00–04:00 IST` over 56 nights (`896` store-nights × `₹2,300`) costs **₹2,060,800**. Even though each night order generates **+₹48.71** in variable margin, at current unit economics a store needs **`47.2` night orders per store-night** just to break even (`₹2,300 / ₹48.71`), whereas the network averages only **`32.7` orders per store-night** (`29,343 / 896`).",
            "2. **₹24.00/Order Higher Night Rider Payouts:** Rider cost jumps from a daytime average of **₹34.81** (`₹34` during `06:00–21:59`) to **₹58.00** during `00:00–03:59` (**+66.6%**).",
            "3. **Smaller Night Baskets (`-₹100.22` AOV Gap) + Free Delivery Subsidy:** Night orders average **₹475.08** vs. **₹575.30** during the day, reducing gross margin per order by ~₹22. Meanwhile, waiving the ₹25 delivery fee for the `free_delivery` cohort pulled average night delivery fee down to **₹11.58** (vs. **₹15.00** in the day).",
            f"4. **Higher Night Refund Incidence (`2.72%` vs. `1.81%`):** Night refund rate is **50% higher** than daytime (`₹378,998.28` refunded across `1,357` orders, or `2.7188%` of night GMV vs. `1.8104%` in the day). *(Note: cancellation rate is slightly lower at night — `{night_cancel_pct:.2f}%` vs. `{day_cancel_pct:.2f}%` daytime and `{overall_cancel_pct:.2f}%` overall — showing fulfillment speed is strong, while post-delivery quality/picking accuracy drives refunds.)*",
            "",
            "---",
            "",
            "## 4. City-Wise Net GMV & Night Losses",
            "",
            "| City | Net GMV Rank (Since Launch) | Net GMV (₹) | Night Orders | Orders / Store-Night | Night AOV (₹) | Fixed Cost / Night Order (₹) | Night CM / Order (₹) | Total Night Loss (₹) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )

    cd_map = cd.set_index("city")
    q2_map = q2_df.set_index("city")
    for _, r in q7_df.iterrows():
        city = str(r["city"])
        gmv_r = q2_map.loc[city]
        den_r = cd_map.loc[city]
        lines.append(
            f"| **{city}** | #{int(gmv_r['city_rank'])} | ₹{gmv_r['net_gmv_inr']:,.2f} | {int(r['night_orders']):,} | "
            f"{den_r['orders_per_store_night']:.2f} | ₹{den_r['night_aov']:,.2f} | ₹{den_r['fixed_store_cost_per_order']:,.2f} | "
            f"**-₹{abs(float(r['contribution_margin_per_night_order_inr'])):,.2f}** | -₹{abs(float(r['total_contribution_margin_inr'])):,.2f} |"
        )

    lines.extend(
        [
            "",
            "### Key City Diagnostic: Order Density Explains Everything",
            "- Across all four cities, Night AOV (`₹471.39`–`₹478.21`), Net Revenue per order (`₹112.68`–`₹114.65`), and On-Time % (`79.92%`–`80.73%`) are nearly identical, and every city operates **4 night-enabled stores** (`224` store-nights = `₹515,200` fixed store cost per city).",
            "- **Hyderabad (`-₹52.14/order`)** and **Gurugram (`-₹50.65/order`)** suffer catastrophic unit losses purely because they average only **22.59** and **23.39 orders per store-night** — pushing fixed store overhead above **₹98–₹102 per order**.",
            "- **Bengaluru (`44.96 orders/store-night`, `-₹1.77/order`)** and **Mumbai (`40.06 orders/store-night`, `-₹9.41/order`)** are already close to breakeven and would turn immediately profitable with fee/basket adjustments.",
            "",
            "### Free-Delivery Experiment Margin Reality Check",
            f"- **Control (`₹25.00` delivery fee, `13,589` orders):** Average GMV `₹{ee_ctrl['avg_gmv']:,.2f}`, Variable Margin **+₹{ee_ctrl['var_cm_per_order']:,.2f}/order**, Total Variable Margin = **₹{ctrl_total_var_cm:,.2f}**.",
            f"- **Free Delivery (`₹0.00` delivery fee, `15,754` orders):** Average GMV `₹{ee_free['avg_gmv']:,.2f}`, Variable Margin **+₹{ee_free['var_cm_per_order']:,.2f}/order**, Total Variable Margin = **₹{free_total_var_cm:,.2f}**.",
            f"- **Takeaway:** Although free delivery lifted night orders by **+14.86%**, giving away ₹25 on every order reduced total variable margin generated by **₹{ctrl_total_var_cm - free_total_var_cm:,.2f}** (`₹586,994` vs. `₹842,382`). With the ₹25 fee restored (`₹{ee_ctrl['var_cm_per_order']:,.2f}` variable margin/order), store-night breakeven drops from **{breakeven_current:.1f}** to **{breakeven_paid_fee:.1f} orders/store-night**.",
            "",
            "---",
            "",
            "## 5. Data Cleaning & Verification Audit (`22 / 22` Passed)",
            "",
            "### Phase 1 Cleaning Summary (`src/clean_data.py`)",
            "- **Raw dataset:** `340,249` rows in `data/raw/orders.csv` (`16` weeks, `2026-08-03` to `2026-11-22`). Raw CSVs were never modified.",
            "- **Duplicate order removal (`3,702` rows):** Removed `1,133` exact full-row duplicates and investigated all `2,569` remaining duplicate `order_id` pairs (`2,424` delivered, `81` refunded, `64` cancelled). After standardizing 13 city spelling variants (`BLR`, `Bombay`, `Gurgaon`, `Hyd`, etc.) and converting `102,224` UTC rows (`legacy_pos` / `Z`) to IST (`+05:30`), **0 pairs had business-column conflicts**; retained one canonical record per `order_id`.",
            "- **Test & Cancelled order handling:** Removed `900` unique test rows (`is_test = True`, all `C_TEST_QA`) and preserved `8,661` real `CANCELLED` orders separately in `cleaned_data/orders_cancelled.csv` (`2.66%` overall cancellation rate).",
            "- **Refund timestamp discovery:** Verified `10,005 / 10,005` refunds link 1-to-1 to a delivered parent order via `base_order_id`, with **0** ID/city mismatches. Every refund was stamped **+6 hours after** its parent order (causing `4,303` refunds to flip Night/Day and `33` to cross the `2026-09-28` launch boundary), so all refund metrics (`Q2`, `Q9`) were attributed to the **parent order's** period.",
            "- **Integrity checks:** `0` missing `delivered_minutes` or invalid numeric values in `316,981` delivered orders; `0` orphan foreign keys across `customers` (`42,000`), `stores` (`28`), `riders` (`240`), and `experiment_assignment` (`42,000` eligible pre-launch users).",
            "",
            "### Phase 2 Verification (`22 / 22` DuckDB SQL vs. Pandas Checks Passed)",
            "",
            "| Question | Metric Verified | DuckDB SQL | Pandas | Match |",
            "|---|---|---:|---:|:---:|",
        ]
    )

    for _, r in ver_df.iterrows():
        lines.append(
            f"| {r['question']} | {r['metric']} | {r['sql_value']} | {r['pandas_value']} | {'PASS' if r['match'] else 'FAIL'} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 6. Actionable Business Recommendations",
            "",
            "1. **End Blanket Free Night Delivery; Introduce Basket-Gated Fee Waivers (`₹599+` or `₹649+`):**",
            f"   - *Evidence:* Blanket free delivery cut variable margin from **₹{ee_ctrl['var_cm_per_order']:,.2f}** (`control`) to **₹{ee_free['var_cm_per_order']:,.2f}** (`free_delivery`) with zero AOV lift. Restoring the **₹25** delivery fee on sub-₹599 night baskets lowers store-night breakeven from **{breakeven_current:.1f}** to **{breakeven_paid_fee:.1f}** orders/store-night — immediately turning **Bengaluru (`44.96`)** and **Mumbai (`40.06`)** profitable.",
            "2. **Consolidate Night Dark Stores in Hyderabad & Gurugram (4 → 2 Stores Each):**",
            "   - *Evidence:* Hyderabad (`22.59` orders/store-night, `-₹52.14/order`) and Gurugram (`23.39` orders/store-night, `-₹50.65/order`) cannot absorb `₹2,300/night` across 4 stores each. Consolidating night coverage to **2 hub stores per city** doubles density to ~`45–47` orders/store-night and cuts fixed store overhead by **₹515,200** over 8 weeks (`50%` reduction), eliminating ~`₹50/order` in fixed overhead.",
            "3. **Grow Night Basket Size (AOV `₹475` → `₹575+`) via Late-Night Bundles & Minimum Order Thresholds:**",
            "   - *Evidence:* Night AOV trails daytime by **₹100.22** (`₹475.08` vs. `₹575.30`). Because rider (`₹58`) and packaging (`₹7`) are flat per order regardless of basket size, lifting Night AOV by `₹100` adds **+₹22/order** in gross margin at zero extra fulfillment cost.",
            "4. **Audit Night Picking & Cold-Chain QA to Cut Night Refunds (`2.72%` → `<1.85%`):**",
            "   - *Evidence:* Night orders deliver faster (`80.31%` on-time vs. `66.58%` day) yet suffer a **50% higher refund rate** (`2.7188%` vs. `1.8104%`, costing `₹378,998.28` in refunded GMV). Tightening night-shift packing checklists and SKU availability sync will recover ~`₹125,000+` in lost GMV.",
            "5. **Leverage High Night Retention (`85.72%` Repeat Rate) with Paid Night Passes:**",
            "   - *Evidence:* `7,687` of `8,968` night customers already repeat without permanent subsidies. Offer a paid **Night Owl Pass** (`₹99/month` for free delivery above `₹499`) to lock in high-frequency users while funding rider costs upfront.",
            "",
        ]
    )

    return "\n".join(lines)


def build_html_for_pdf(
    answer_df: pd.DataFrame,
    ver_df: pd.DataFrame,
    q2_df: pd.DataFrame,
    q6_df: pd.DataFrame,
    q7_df: pd.DataFrame,
    extra: dict[str, pd.DataFrame],
) -> str:
    """Render a clean, print-ready HTML document for Chrome headless PDF export."""
    ue = extra["unit_econ"]
    ue_night = ue.iloc[0]
    ue_day = ue.iloc[1]
    cd = extra["city_density"].set_index("city")
    q2_map = q2_df.set_index("city")
    ee = extra["exp_econ"]
    ee_free = ee[ee["experiment_group"] == "free_delivery"].iloc[0]
    ee_ctrl = ee[ee["experiment_group"] == "control"].iloc[0]
    night_var_cm = float(ue_night["avg_net_rev"]) - float(ue_night["avg_rider_cost"]) - 7.0
    night_fixed_po = float(q6_df.iloc[0]["total_night_store_cost_inr"]) / int(q6_df.iloc[0]["delivered_orders"])

    answer_rows_html = "\n".join(
        f"<tr><td><strong>{html.escape(str(r['question_id']))}</strong></td>"
        f"<td>{html.escape(str(r['business_question']))}</td>"
        f"<td>{html.escape(str(r['final_answer']))}</td>"
        f"<td><code>{html.escape(str(r['sql_file']))}</code></td></tr>"
        for _, r in answer_df.iterrows()
    )

    city_rows_html = ""
    for _, r in q7_df.iterrows():
        c = str(r["city"])
        gmv_r = q2_map.loc[c]
        den_r = cd.loc[c]
        city_rows_html += (
            f"<tr><td><strong>{html.escape(c)}</strong></td>"
            f"<td class='num'>#{int(gmv_r['city_rank'])}</td>"
            f"<td class='num'>₹{gmv_r['net_gmv_inr']:,.2f}</td>"
            f"<td class='num'>{int(r['night_orders']):,}</td>"
            f"<td class='num'>{den_r['orders_per_store_night']:.2f}</td>"
            f"<td class='num'>₹{den_r['fixed_store_cost_per_order']:,.2f}</td>"
            f"<td class='num neg'><strong>-₹{abs(float(r['contribution_margin_per_night_order_inr'])):,.2f}</strong></td>"
            f"<td class='num neg'>-₹{abs(float(r['total_contribution_margin_inr'])):,.2f}</td></tr>"
        )

    sql_blocks_html = "\n".join(
        f"<div class='sql-card'>"
        f"<div class='sql-head'><strong>{html.escape(str(r['question_id']))}:</strong> {html.escape(str(r['business_question']))}</div>"
        f"<div class='sql-ans'><strong>Answer:</strong> {html.escape(str(r['final_answer']))} &nbsp;|&nbsp; <code>{html.escape(str(r['sql_file']))}</code></div>"
        f"<pre><code>{html.escape(str(r['sql_query']))}</code></pre>"
        f"</div>"
        for _, r in answer_df.iterrows()
    )

    ver_rows_html = "\n".join(
        f"<tr><td>{html.escape(str(r['question']))}</td>"
        f"<td>{html.escape(str(r['metric']))}</td>"
        f"<td class='num'>{html.escape(str(r['sql_value']))}</td>"
        f"<td class='num'>{html.escape(str(r['pandas_value']))}</td>"
        f"<td class='pos'><strong>{'PASS' if r['match'] else 'FAIL'}</strong></td></tr>"
        for _, r in ver_df.iterrows()
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Zippto Night Owl — Final Business Report</title>
<style>
  @page {{ size: A4; margin: 14mm 14mm 15mm 14mm; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #111827; font-size: 9.6pt; line-height: 1.42; margin: 0; }}
  .cover {{ background: linear-gradient(135deg, #0f172a, #1e3a8a); color: #ffffff; padding: 18px 22px; border-radius: 8px; margin-bottom: 14px; }}
  .cover h1 {{ margin: 0 0 4px 0; font-size: 18pt; }}
  .cover p {{ margin: 0; font-size: 9.5pt; color: #dbeafe; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 10px 0 14px 0; }}
  .kpi {{ border: 1px solid #d1d5db; border-radius: 6px; padding: 8px 10px; background: #f9fafb; }}
  .kpi-l {{ font-size: 7.8pt; color: #4b5563; font-weight: 600; }}
  .kpi-v {{ font-size: 12.5pt; font-weight: 700; margin: 2px 0; }}
  .kpi-s {{ font-size: 7.5pt; color: #6b7280; }}
  h2 {{ color: #1e3a8a; border-bottom: 2px solid #e5e7eb; padding-bottom: 3px; margin: 14px 0 8px 0; font-size: 12pt; page-break-after: avoid; }}
  h3 {{ color: #1f2937; margin: 10px 0 5px 0; font-size: 10.2pt; page-break-after: avoid; }}
  table {{ width: 100%; border-collapse: collapse; margin: 6px 0 12px 0; font-size: 8.5pt; }}
  th, td {{ border: 1px solid #d1d5db; padding: 5px 6px; text-align: left; vertical-align: top; }}
  th {{ background: #f3f4f6; color: #111827; font-weight: 700; }}
  td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .neg {{ color: #b91c1c; }}
  .pos {{ color: #047857; }}
  .callout {{ background: #fef2f2; border-left: 4px solid #dc2626; padding: 8px 12px; border-radius: 4px; margin: 8px 0; font-size: 9pt; }}
  code {{ font-family: Consolas, monospace; font-size: 8.2pt; background: #f3f4f6; padding: 1px 4px; border-radius: 3px; }}
  .sql-card {{ border: 1px solid #e5e7eb; border-radius: 6px; padding: 8px 10px; margin-bottom: 9px; page-break-inside: avoid; }}
  .sql-head {{ font-size: 9pt; color: #1e3a8a; margin-bottom: 2px; }}
  .sql-ans {{ font-size: 8.4pt; color: #374151; margin-bottom: 5px; }}
  pre {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 4px; padding: 6px 8px; margin: 0; font-size: 7.4pt; white-space: pre-wrap; word-break: break-word; line-height: 1.32; }}
  .page-break {{ page-break-before: always; }}
  ul, ol {{ margin: 4px 0 10px 18px; padding: 0; }}
  li {{ margin-bottom: 4px; }}
</style>
</head>
<body>

<div class="cover">
  <h1>Zippto Night Owl — Night Delivery Profitability Analysis</h1>
  <p>Final Business Report | India AI Open, Round 2 — Data Analyst (Build) | Dataset v1.1 (16 Weeks, IST)</p>
</div>

<div class="kpi-grid">
  <div class="kpi"><div class="kpi-l">Delivered Orders (16 Wks)</div><div class="kpi-v">316,981</div><div class="kpi-s">3,702 dups removed; 102,224 UTC→IST</div></div>
  <div class="kpi"><div class="kpi-l">Night Order Share</div><div class="kpi-v">16.89%</div><div class="kpi-s">29,343 night / 173,726 launch orders</div></div>
  <div class="kpi"><div class="kpi-l">Night Contribution Margin</div><div class="kpi-v neg">-₹21.52 / order</div><div class="kpi-s">vs +₹97.17 Day (-₹6.32L night loss)</div></div>
  <div class="kpi"><div class="kpi-l">Night Repeat &amp; Lift</div><div class="kpi-v pos">85.72% | +14.86%</div><div class="kpi-s">Repeat rate | Free-delivery lift</div></div>
</div>

<div class="callout">
  <strong>Executive Verdict:</strong> Night Owl proves strong customer demand (<strong>85.72%</strong> repeat rate, <strong>80.31%</strong> on-time vs. <strong>66.58%</strong> day), but loses <strong>-₹21.52 per order</strong> because ₹2,300/store-night fixed costs (<strong>₹70.23/order</strong>) and ₹58 rider payouts overwhelm a lower AOV (₹475.08) and free-delivery subsidies. <strong>Hyderabad (-₹52.14)</strong> and <strong>Gurugram (-₹50.65)</strong> account for 84% of total night losses due to low store-night order density (~23 orders/night vs. 45 in Bengaluru).
</div>

<h2>1. Official 12-Question Answer Table</h2>
<table>
  <thead><tr><th style="width:6%">#</th><th style="width:35%">Business Question</th><th style="width:39%">Verified Answer</th><th style="width:20%">SQL File</th></tr></thead>
  <tbody>{answer_rows_html}</tbody>
</table>

<h2>2. Unit Economics &amp; City Night Losses (Since Launch)</h2>
<table>
  <thead><tr><th>Metric per Delivered Order</th><th class="num">Night (00:00–04:00)</th><th class="num">Day (04:00–24:00)</th></tr></thead>
  <tbody>
    <tr><td>Average Order Value (GMV)</td><td class="num">₹{ue_night['avg_gmv']:,.2f}</td><td class="num">₹{ue_day['avg_gmv']:,.2f}</td></tr>
    <tr><td>Net Revenue (22% of GMV−Discount + Delivery Fee)</td><td class="num">₹{ue_night['avg_net_rev']:,.2f}</td><td class="num">₹{ue_day['avg_net_rev']:,.2f}</td></tr>
    <tr><td>Rider Cost + Packaging (₹7.00)</td><td class="num">-₹{float(ue_night['avg_rider_cost']) + 7.0:,.2f}</td><td class="num">-₹{float(ue_day['avg_rider_cost']) + 7.0:,.2f}</td></tr>
    <tr><td>Variable Margin (Before Store Fixed Cost)</td><td class="num pos">+₹{night_var_cm:,.2f}</td><td class="num pos">+₹{float(q6_df.iloc[1]['contribution_margin_per_order_inr']):,.2f}</td></tr>
    <tr><td>Fixed Night Store Cost (896 store-nights × ₹2,300)</td><td class="num neg">-₹{night_fixed_po:,.2f}</td><td class="num">₹0.00</td></tr>
    <tr><td><strong>Contribution Margin per Order</strong></td><td class="num neg"><strong>-₹{abs(float(q6_df.iloc[0]['contribution_margin_per_order_inr'])):,.2f}</strong></td><td class="num pos"><strong>+₹{float(q6_df.iloc[1]['contribution_margin_per_order_inr']):,.2f}</strong></td></tr>
  </tbody>
</table>

<table>
  <thead><tr><th>City</th><th class="num">GMV Rank</th><th class="num">Net GMV (₹)</th><th class="num">Night Orders</th><th class="num">Orders / Store-Night</th><th class="num">Fixed Cost / Order</th><th class="num">Night CM / Order</th><th class="num">Total Night Loss</th></tr></thead>
  <tbody>{city_rows_html}</tbody>
</table>

<h2>3. Actionable Business Recommendations</h2>
<ol>
  <li><strong>Replace Blanket Free Delivery with Basket-Gated Waivers (₹599+):</strong> Restoring the ₹25 fee lifts variable margin from ₹{ee_free['var_cm_per_order']:,.2f} (<code>free_delivery</code>) to ₹{ee_ctrl['var_cm_per_order']:,.2f} (<code>control</code>), lowering breakeven from 47.2 to 37.1 orders/store-night and turning Bengaluru (44.96) and Mumbai (40.06) profitable immediately.</li>
  <li><strong>Consolidate Night Stores in Hyderabad &amp; Gurugram (4 → 2 Stores Each):</strong> Doubles density from ~23 to ~45+ orders/store-night and saves ₹515,200 over 8 weeks in fixed store costs.</li>
  <li><strong>Lift Night AOV (₹475 → ₹575+):</strong> Late-night bundles and higher minimum baskets add +₹22/order in gross margin with zero extra rider/packaging cost.</li>
  <li><strong>Audit Night Picking QA to Lower Refund Rate (2.72% → &lt;1.85%):</strong> Night refunds cost ₹378,998.28 (50% higher than daytime despite 80.31% on-time speed).</li>
  <li><strong>Monetize 85.72% Night Retention via a Paid Night Owl Pass:</strong> Convert repeat night shoppers without eroding per-order margins.</li>
</ol>

<div class="page-break"></div>
<h2>4. Data Cleaning &amp; 22/22 SQL-vs-Pandas Verification</h2>
<ul>
  <li><strong>Raw vs. Cleaned Orders:</strong> 340,249 raw rows → 3,702 duplicate rows removed (1,133 exact + 2,569 post-normalization pairs with 0 conflicts) → 900 test rows removed → 316,981 delivered orders, 10,005 parent-linked refunds, and 8,661 cancelled orders preserved separately (2.66% cancellation rate).</li>
  <li><strong>UTC/IST &amp; Refund Attribution:</strong> Converted 102,224 UTC rows to IST (+05:30). Linked 10,005/10,005 refunds to parent delivered orders (correcting for +6h refund timestamps affecting 4,303 night/day flags and 33 launch-boundary rows).</li>
</ul>
<table>
  <thead><tr><th>Question</th><th>Metric Verified</th><th class="num">DuckDB SQL</th><th class="num">Pandas</th><th>Status</th></tr></thead>
  <tbody>{ver_rows_html}</tbody>
</table>

<div class="page-break"></div>
<h2>5. Appendix: All 12 DuckDB SQL Queries</h2>
{sql_blocks_html}

</body>
</html>
"""


def render_pdf(html_path: Path, pdf_path: Path) -> None:
    """Convert the generated HTML report into a PDF using headless Chrome or Edge."""
    browser = next((p for p in CHROME_PATHS if p.exists()), None)
    if browser is None:
        raise RuntimeError("Neither Google Chrome nor Microsoft Edge was found for PDF generation.")

    file_uri = html_path.resolve().as_uri()
    with tempfile.TemporaryDirectory() as tmp_dir:
        cmd = [
            str(browser),
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            f"--user-data-dir={tmp_dir}",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path.resolve()}",
            file_uri,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not pdf_path.exists() or pdf_path.stat().st_size == 0:
            raise RuntimeError(f"PDF generation failed (code={proc.returncode}): {proc.stderr}")


def main() -> None:
    """Generate answer_table.csv, Markdown report, and PDF report inside reports/."""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    summary_df = pd.read_csv(RESULTS_DIR / "all_12_answers_summary.csv")
    ver_df = pd.read_csv(RESULTS_DIR / "sql_vs_pandas_verification.csv")
    q2_df = pd.read_csv(RESULTS_DIR / "q02_net_gmv_by_city.csv")
    q6_df = pd.read_csv(RESULTS_DIR / "q06_contribution_margin_night_vs_day.csv")
    q7_df = pd.read_csv(RESULTS_DIR / "q07_city_most_negative_night_cm.csv")
    q9_df = pd.read_csv(RESULTS_DIR / "q09_refund_rate_night_vs_day.csv")
    q12_df = pd.read_csv(RESULTS_DIR / "q12_experiment_lift.csv")

    extra = fetch_supporting_unit_economics()
    answer_df = build_answer_table(summary_df)

    answer_csv_path = REPORTS_DIR / "answer_table.csv"
    md_path = REPORTS_DIR / "zippto_night_owl_business_report.md"
    html_tmp_path = REPORTS_DIR / "_report_print.html"
    pdf_path = REPORTS_DIR / "zippto_night_owl_business_report.pdf"

    answer_df.to_csv(answer_csv_path, index=False, encoding="utf-8-sig")
    md_text = build_markdown_report(answer_df, ver_df, q2_df, q6_df, q7_df, q9_df, q12_df, extra)
    md_path.write_text(md_text, encoding="utf-8")

    html_text = build_html_for_pdf(answer_df, ver_df, q2_df, q6_df, q7_df, extra)
    html_tmp_path.write_text(html_text, encoding="utf-8")
    try:
        render_pdf(html_tmp_path, pdf_path)
    finally:
        if html_tmp_path.exists():
            html_tmp_path.unlink()

    print(f"Created: {answer_csv_path} ({answer_csv_path.stat().st_size:,} bytes, {len(answer_df)} rows)")
    print(f"Created: {md_path} ({md_path.stat().st_size:,} bytes)")
    print(f"Created: {pdf_path} ({pdf_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
