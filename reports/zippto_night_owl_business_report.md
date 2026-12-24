# Zippto Night Owl — Night Delivery Profitability Analysis
**Final Business Report | India AI Open, Round 2 — Data Analyst (Build)**

---

## 1. Executive Summary

Zippto launched **Night Owl** (`00:00–04:00 IST`) across 16 night-enabled dark stores (4 per city in Bengaluru, Mumbai, Gurugram, and Hyderabad) on **28 September 2026**. Across 16 weeks (`2026-08-03` to `2026-11-22 IST`), we cleaned **340,249** raw order rows into **316,981** delivered orders, **10,005** parent-linked refund rows, and **8,661** cancelled orders, and answered all 12 competition questions in DuckDB SQL with **22/22 independent Pandas verification checks passing**.

### Core Verdict: Strong Product-Market Fit, Negative Unit Economics
- **Customers love Night Owl:** Night orders account for **16.89%** (`29,343 / 173,726`) of all post-launch orders, achieve **80.31%** on-time delivery (vs. **66.58%** in the day), and drive an exceptional **85.72%** repeat rate (`7,687 / 8,968` night customers ordered 2+ times).
- **But every night order loses money:** Night orders post a contribution margin of **-₹21.52 per order** (**-₹631,513.43** total loss over 8 weeks) compared to **+₹97.17 per order** (**+₹14,030,313.76** total profit) during daytime hours.
- **Worst-performing city:** **Hyderabad** loses **-₹52.14 per night order** (`-₹263,896.17` total), closely followed by **Gurugram** (`-₹50.65`), whereas **Mumbai** (`-₹9.41`) and **Bengaluru** (`-₹1.77`) are near breakeven.
- **The Free-Delivery Paradox:** The `free_delivery` experiment successfully lifted night orders per assigned user by **+14.86%** (`0.7467` vs. `0.6501`), **but destroyed margin** by waiving the ₹25 delivery fee without raising basket size (`₹475.54` vs. `₹474.54`).

---

## 2. Official 12-Question Answer Table (With Exact SQL Queries)

| # | Business Question | Verified Answer | SQL File |
|---|---|---|---|
| **Q1** | How many delivered orders are there after cleaning (all 16 weeks)? | 316,981 | `sql/q01_delivered_orders.sql` |
| **Q2** | What is the net GMV (GMV minus refunds) by city since launch? Rank the cities. | #1 Bengaluru: ₹32,123,771.74; #2 Mumbai: ₹29,164,027.49; #3 Gurugram: ₹17,017,372.66; #4 Hyderabad: ₹16,815,852.52 | `sql/q02_net_gmv_by_city.sql` |
| **Q3** | What share of orders since launch are night orders (%)? | 16.8904% (29,343 / 173,726) | `sql/q03_night_order_share.sql` |
| **Q4** | What is the average order value (GMV) of night orders and of day orders since launch? | Night: ₹475.08 | Day: ₹575.30 | `sql/q04_aov_night_vs_day.sql` |
| **Q5** | What is the on-time % (delivered within the promised minutes) for night and for day orders since launch? | Night: 80.3122% | Day: 66.5840% | `sql/q05_ontime_pct_night_vs_day.sql` |
| **Q6** | What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)? | Night: ₹-21.52 | Day: ₹97.17 | `sql/q06_contribution_margin_night_vs_day.sql` |
| **Q7** | Which city has the most negative contribution margin per night order? | Hyderabad (₹-52.14 per night order) | `sql/q07_city_most_negative_night_cm.sql` |
| **Q8** | What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more? | 85.7159% (7,687 / 8,968) | `sql/q08_night_repeat_rate.sql` |
| **Q9** | What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch? | Night: 2.7188% | Day: 1.8104% | `sql/q09_refund_rate_night_vs_day.sql` |
| **Q10** | How many duplicate order rows did you remove? | 3,702 (1,133 exact + 2,569 post-norm) | `sql/q10_duplicate_orders_removed.sql` |
| **Q11** | How many raw rows have timestamps stamped in UTC? | 102,224 (30.0439%) | `sql/q11_raw_utc_rows.sql` |
| **Q12** | Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift? | free_delivery: 0.746706 | control: 0.650129 | Lift: +14.8550% | `sql/q12_experiment_lift.sql` |

### Exact DuckDB SQL Queries & Detailed Outputs

#### Q1. How many delivered orders are there after cleaning (all 16 weeks)?
- **Verified Answer:** 316,981
- **Source File:** `sql/q01_delivered_orders.sql`

```sql
-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT
    COUNT(*) AS delivered_orders_count,
    MIN(order_date_ist) AS first_order_date_ist,
    MAX(order_date_ist) AS last_order_date_ist
FROM orders_delivered;
```

#### Q2. What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
- **Verified Answer:** #1 Bengaluru: ₹32,123,771.74; #2 Mumbai: ₹29,164,027.49; #3 Gurugram: ₹17,017,372.66; #4 Hyderabad: ₹16,815,852.52
- **Source File:** `sql/q02_net_gmv_by_city.sql`

```sql
-- Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
-- Refunds are negative GMV rows linked to their parent delivered order via base_order_id.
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
```

#### Q3. What share of orders since launch are night orders (%)?
- **Verified Answer:** 16.8904% (29,343 / 173,726)
- **Source File:** `sql/q03_night_order_share.sql`

```sql
-- Q3: What share of orders since launch are night orders (%)?
-- Night = orders placed between 00:00 and 04:00 IST (order_hour_ist IN (0, 1, 2, 3)).
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS day_orders,
    COUNT(*) AS total_orders_since_launch,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_order_share_pct
FROM orders_delivered
WHERE is_since_launch = TRUE;
```

#### Q4. What is the average order value (GMV) of night orders and of day orders since launch?
- **Verified Answer:** Night: ₹475.08 | Day: ₹575.30
- **Source File:** `sql/q04_aov_night_vs_day.sql`

```sql
-- Q4: What is the average order value (GMV) of night orders and of day orders since launch?
SELECT
    CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (04:00-24:00 IST)' END AS order_period,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS total_gmv_inr,
    ROUND(AVG(gmv), 2) AS avg_order_value_inr
FROM orders_delivered
WHERE is_since_launch = TRUE
GROUP BY is_night
ORDER BY is_night DESC;
```

#### Q5. What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?
- **Verified Answer:** Night: 80.3122% | Day: 66.5840%
- **Source File:** `sql/q05_ontime_pct_night_vs_day.sql`

```sql
-- Q5: What is the on-time % (delivered within the promised minutes)
-- for night and for day orders since launch?
SELECT
    CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (04:00-24:00 IST)' END AS order_period,
    COUNT(*) AS delivered_orders,
    SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(
        100.0 * SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) / COUNT(*),
        4
    ) AS on_time_pct
FROM orders_delivered
WHERE is_since_launch = TRUE
GROUP BY is_night
ORDER BY is_night DESC;
```

#### Q6. What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)?
- **Verified Answer:** Night: ₹-21.52 | Day: ₹97.17
- **Source File:** `sql/q06_contribution_margin_night_vs_day.sql`

```sql
-- Q6: What is the contribution margin per order for night and for day orders since launch
-- (net revenue after discounts, minus rider cost, packaging and night store cost,
-- including store-nights with no orders)?
WITH launch_dates AS (
    SELECT CAST(gs.d AS DATE) AS night_date
    FROM generate_series(
        (SELECT MIN(CAST(order_date_ist AS DATE)) FROM orders_delivered WHERE is_since_launch = TRUE),
        (SELECT MAX(CAST(order_date_ist AS DATE)) FROM orders_delivered WHERE is_since_launch = TRUE),
        INTERVAL 1 DAY
    ) AS gs(d)
),
night_store_calendar AS (
    -- Every night-enabled store x every calendar night since launch (includes 0-order store-nights)
    SELECT
        s.store_id,
        s.city,
        d.night_date,
        cp.night_store_cost_per_store_per_night_inr AS store_night_cost
    FROM stores s
    CROSS JOIN launch_dates d
    CROSS JOIN cost_parameters cp
    WHERE s.night_enabled = TRUE
),
night_store_orders AS (
    -- Map night orders per store-night to confirm coverage including zero-order nights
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
```

#### Q7. Which city has the most negative contribution margin per night order?
- **Verified Answer:** Hyderabad (₹-52.14 per night order)
- **Source File:** `sql/q07_city_most_negative_night_cm.sql`

```sql
-- Q7: Which city has the most negative contribution margin per night order?
WITH launch_dates AS (
    SELECT CAST(gs.d AS DATE) AS night_date
    FROM generate_series(
        (SELECT MIN(CAST(order_date_ist AS DATE)) FROM orders_delivered WHERE is_since_launch = TRUE),
        (SELECT MAX(CAST(order_date_ist AS DATE)) FROM orders_delivered WHERE is_since_launch = TRUE),
        INTERVAL 1 DAY
    ) AS gs(d)
),
city_night_store_costs AS (
    -- Every night-enabled store x every night since launch by city (includes 0-order store-nights)
    SELECT
        s.city,
        COUNT(*) AS store_nights_billed,
        SUM(cp.night_store_cost_per_store_per_night_inr) AS total_night_store_cost_inr
    FROM stores s
    CROSS JOIN launch_dates d
    CROSS JOIN cost_parameters cp
    WHERE s.night_enabled = TRUE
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
```

#### Q8. What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?
- **Verified Answer:** 85.7159% (7,687 / 8,968)
- **Source File:** `sql/q08_night_repeat_rate.sql`

```sql
-- Q8: What is the night repeat rate: of customers with at least one night order
-- since launch, what % placed 2 or more?
WITH customer_night_counts AS (
    SELECT
        customer_id,
        COUNT(*) AS night_order_count
    FROM orders_delivered
    WHERE is_since_launch = TRUE
      AND is_night = TRUE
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
```

#### Q9. What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?
- **Verified Answer:** Night: 2.7188% | Day: 1.8104%
- **Source File:** `sql/q09_refund_rate_night_vs_day.sql`

```sql
-- Q9: What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?
-- Refunds are linked by base_order_id and attributed to the PARENT order's night/day & launch period.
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
)
SELECT
    CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (04:00-24:00 IST)' END AS order_period,
    COUNT(*) AS delivered_orders,
    SUM(is_refunded_order) AS refunded_orders,
    ROUND(SUM(order_gmv), 2) AS gross_gmv_inr,
    ROUND(SUM(refunded_gmv), 2) AS refunded_gmv_inr,
    ROUND(100.0 * SUM(refunded_gmv) / SUM(order_gmv), 4) AS refund_rate_gmv_pct
FROM orders_with_refunds
GROUP BY is_night
ORDER BY is_night DESC;
```

#### Q10. How many duplicate order rows did you remove?
- **Verified Answer:** 3,702 (1,133 exact + 2,569 post-norm)
- **Source File:** `sql/q10_duplicate_orders_removed.sql`

```sql
-- Q10: How many duplicate order rows did you remove?
-- Computed directly from raw_orders (total raw rows minus distinct order_ids).
WITH exact_dedup AS (
    SELECT DISTINCT * FROM raw_orders
)
SELECT
    (SELECT COUNT(*) FROM raw_orders) AS raw_order_rows,
    (SELECT COUNT(*) FROM exact_dedup) AS rows_after_exact_dedup,
    (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM exact_dedup) AS exact_duplicate_rows_removed,
    (SELECT COUNT(DISTINCT order_id) FROM raw_orders) AS unique_order_ids,
    (SELECT COUNT(*) FROM exact_dedup) - (SELECT COUNT(DISTINCT order_id) FROM raw_orders) AS post_normalization_duplicate_rows_removed,
    (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(DISTINCT order_id) FROM raw_orders) AS total_duplicate_order_rows_removed;
```

#### Q11. How many raw rows have timestamps stamped in UTC?
- **Verified Answer:** 102,224 (30.0439%)
- **Source File:** `sql/q11_raw_utc_rows.sql`

```sql
-- Q11: How many raw rows have timestamps stamped in UTC?
SELECT
    COUNT(*) AS total_raw_rows,
    SUM(
        CASE
            WHEN source_system = 'legacy_pos' OR created_at LIKE '%Z' THEN 1
            ELSE 0
        END
    ) AS raw_utc_rows,
    ROUND(
        100.0 * SUM(
            CASE
                WHEN source_system = 'legacy_pos' OR created_at LIKE '%Z' THEN 1
                ELSE 0
            END
        ) / COUNT(*),
        4
    ) AS raw_utc_share_pct
FROM raw_orders;
```

#### Q12. Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?
- **Verified Answer:** free_delivery: 0.746706 | control: 0.650129 | Lift: +14.8550%
- **Source File:** `sql/q12_experiment_lift.sql`

```sql
-- Q12: Experiment: how many night orders per assigned user did the free-delivery group
-- and the control group place since launch, and what is the % lift?
-- Denominator includes ALL assigned users in experiment_assignment (including 0-order users).
WITH post_launch_night_orders AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM orders_delivered
    WHERE is_since_launch = TRUE
      AND is_night = TRUE
    GROUP BY customer_id
),
group_metrics AS (
    SELECT
        e.experiment_group,
        COUNT(*) AS assigned_users,
        SUM(CASE WHEN COALESCE(p.night_orders, 0) > 0 THEN 1 ELSE 0 END) AS users_with_night_orders,
        SUM(COALESCE(p.night_orders, 0)) AS total_night_orders,
        1.0 * SUM(COALESCE(p.night_orders, 0)) / COUNT(*) AS night_orders_per_assigned_user
    FROM experiment_assignment e
    LEFT JOIN post_launch_night_orders p
        ON e.customer_id = p.customer_id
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
    ROUND(
        100.0 * (gm.night_orders_per_assigned_user - cb.control_rate) / cb.control_rate,
        4
    ) AS pct_lift_vs_control
FROM group_metrics gm
CROSS JOIN control_baseline cb
ORDER BY gm.experiment_group DESC;
```

---

## 3. Night Owl Profitability & Unit Economics Deep-Dive

### 3.1 Night vs. Day Unit Economics (Per Delivered Order Since Launch)

Per `cost_sheet.json` (`22%` gross margin on `GMV - discount` plus `delivery_fee`, minus hourly rider payout and `₹7.00` packaging, minus `₹2,300/night` per night-enabled store):

| Component (per order) | Night (00:00–04:00 IST) | Day (04:00–24:00 IST) | Night vs. Day Gap |
|---|---:|---:|---:|
| Delivered Orders (Since Launch) | 29,343 | 144,383 | — |
| Average Order Value (GMV) | ₹475.08 | ₹575.30 | -₹100.22 |
| Average Discount | ₹10.84 | ₹11.73 | -₹0.89 |
| Average Delivery Fee Collected | ₹11.58 | ₹15.00 | -₹3.42 |
| **Net Revenue per Order** | **₹113.71** | **₹138.99** | **-₹25.28** |
| Rider Cost per Order | -₹58.00 | -₹34.81 | -₹23.19 |
| Packaging Cost per Order | -₹7.00 | -₹7.00 | ₹0.00 |
| **Variable Margin (Before Store Fixed Cost)** | **+₹48.71** | **+₹97.17** | **-₹48.46** |
| Fixed Night Store Cost (`896 × ₹2,300`) | -₹70.23 | ₹0.00 | -₹70.23 |
| **Contribution Margin per Order** | **-₹21.52** | **+₹97.17** | **-₹118.69** |

### 3.2 Why Are Night Margins Negative?
1. **Fixed Dark-Store Overhead Spread Over Insufficient Volume (`-₹70.23/order`):** Keeping 16 dark stores staffed from `00:00–04:00 IST` over 56 nights (`896` store-nights × `₹2,300`) costs **₹2,060,800**. Even though each night order generates **+₹48.71** in variable margin, at current unit economics a store needs **`47.2` night orders per store-night** just to break even (`₹2,300 / ₹48.71`), whereas the network averages only **`32.7` orders per store-night** (`29,343 / 896`).
2. **₹24.00/Order Higher Night Rider Payouts:** Rider cost jumps from a daytime average of **₹34.81** (`₹34` during `06:00–21:59`) to **₹58.00** during `00:00–03:59` (**+66.6%**).
3. **Smaller Night Baskets (`-₹100.22` AOV Gap) + Free Delivery Subsidy:** Night orders average **₹475.08** vs. **₹575.30** during the day, reducing gross margin per order by ~₹22. Meanwhile, waiving the ₹25 delivery fee for the `free_delivery` cohort pulled average night delivery fee down to **₹11.58** (vs. **₹15.00** in the day).
4. **Higher Night Refund Incidence (`2.72%` vs. `1.81%`):** Night refund rate is **50% higher** than daytime (`₹378,998.28` refunded across `1,357` orders, or `2.7188%` of night GMV vs. `1.8104%` in the day). *(Note: cancellation rate is slightly lower at night — `4.10%` vs. `2.49%` daytime and `2.66%` overall — showing fulfillment speed is strong, while post-delivery quality/picking accuracy drives refunds.)*

---

## 4. City-Wise Net GMV & Night Losses

| City | Net GMV Rank (Since Launch) | Net GMV (₹) | Night Orders | Orders / Store-Night | Night AOV (₹) | Fixed Cost / Night Order (₹) | Night CM / Order (₹) | Total Night Loss (₹) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Hyderabad** | #4 | ₹16,815,852.52 | 5,061 | 22.59 | ₹478.21 | ₹101.80 | **-₹52.14** | -₹263,896.17 |
| **Gurugram** | #3 | ₹17,017,372.66 | 5,239 | 23.39 | ₹471.39 | ₹98.34 | **-₹50.65** | -₹265,379.95 |
| **Mumbai** | #2 | ₹29,164,027.49 | 8,973 | 40.06 | ₹472.94 | ₹57.42 | **-₹9.41** | -₹84,421.58 |
| **Bengaluru** | #1 | ₹32,123,771.74 | 10,070 | 44.96 | ₹477.32 | ₹51.16 | **-₹1.77** | -₹17,815.72 |

### Key City Diagnostic: Order Density Explains Everything
- Across all four cities, Night AOV (`₹471.39`–`₹478.21`), Net Revenue per order (`₹112.68`–`₹114.65`), and On-Time % (`79.92%`–`80.73%`) are nearly identical, and every city operates **4 night-enabled stores** (`224` store-nights = `₹515,200` fixed store cost per city).
- **Hyderabad (`-₹52.14/order`)** and **Gurugram (`-₹50.65/order`)** suffer catastrophic unit losses purely because they average only **22.59** and **23.39 orders per store-night** — pushing fixed store overhead above **₹98–₹102 per order**.
- **Bengaluru (`44.96 orders/store-night`, `-₹1.77/order`)** and **Mumbai (`40.06 orders/store-night`, `-₹9.41/order`)** are already close to breakeven and would turn immediately profitable with fee/basket adjustments.

### Free-Delivery Experiment Margin Reality Check
- **Control (`₹25.00` delivery fee, `13,589` orders):** Average GMV `₹474.54`, Variable Margin **+₹61.99/order**, Total Variable Margin = **₹842,382.11**.
- **Free Delivery (`₹0.00` delivery fee, `15,754` orders):** Average GMV `₹475.54`, Variable Margin **+₹37.26/order**, Total Variable Margin = **₹586,994.04**.
- **Takeaway:** Although free delivery lifted night orders by **+14.86%**, giving away ₹25 on every order reduced total variable margin generated by **₹255,388.07** (`₹586,994` vs. `₹842,382`). With the ₹25 fee restored (`₹61.99` variable margin/order), store-night breakeven drops from **47.2** to **37.1 orders/store-night**.

---

## 5. Data Cleaning & Verification Audit (`22 / 22` Passed)

### Phase 1 Cleaning Summary (`src/clean_data.py`)
- **Raw dataset:** `340,249` rows in `data/raw/orders.csv` (`16` weeks, `2026-08-03` to `2026-11-22`). Raw CSVs were never modified.
- **Duplicate order removal (`3,702` rows):** Removed `1,133` exact full-row duplicates and investigated all `2,569` remaining duplicate `order_id` pairs (`2,424` delivered, `81` refunded, `64` cancelled). After standardizing 13 city spelling variants (`BLR`, `Bombay`, `Gurgaon`, `Hyd`, etc.) and converting `102,224` UTC rows (`legacy_pos` / `Z`) to IST (`+05:30`), **0 pairs had business-column conflicts**; retained one canonical record per `order_id`.
- **Test & Cancelled order handling:** Removed `900` unique test rows (`is_test = True`, all `C_TEST_QA`) and preserved `8,661` real `CANCELLED` orders separately in `cleaned_data/orders_cancelled.csv` (`2.66%` overall cancellation rate).
- **Refund timestamp discovery:** Verified `10,005 / 10,005` refunds link 1-to-1 to a delivered parent order via `base_order_id`, with **0** ID/city mismatches. Every refund was stamped **+6 hours after** its parent order (causing `4,303` refunds to flip Night/Day and `33` to cross the `2026-09-28` launch boundary), so all refund metrics (`Q2`, `Q9`) were attributed to the **parent order's** period.
- **Integrity checks:** `0` missing `delivered_minutes` or invalid numeric values in `316,981` delivered orders; `0` orphan foreign keys across `customers` (`42,000`), `stores` (`28`), `riders` (`240`), and `experiment_assignment` (`42,000` eligible pre-launch users).

### Phase 2 Verification (`22 / 22` DuckDB SQL vs. Pandas Checks Passed)

| Question | Metric Verified | DuckDB SQL | Pandas | Match |
|---|---|---:|---:|:---:|
| Q1 | Delivered orders (16 weeks) | 316981 | 316981 | PASS |
| Q2 | Net GMV rank 1 (Bengaluru) | 32123771.74 | 32123771.74 | PASS |
| Q2 | Net GMV rank 2 (Mumbai) | 29164027.49 | 29164027.49 | PASS |
| Q2 | Net GMV rank 3 (Gurugram) | 17017372.66 | 17017372.66 | PASS |
| Q2 | Net GMV rank 4 (Hyderabad) | 16815852.52 | 16815852.52 | PASS |
| Q3 | Night order share (%) | 16.8904 | 16.8904 | PASS |
| Q4 | Night AOV (INR) | 475.08 | 475.08 | PASS |
| Q4 | Day AOV (INR) | 575.3 | 575.3 | PASS |
| Q5 | Night On-Time % | 80.3122 | 80.3122 | PASS |
| Q5 | Day On-Time % | 66.584 | 66.584 | PASS |
| Q6 | Night CM per order (INR) | -21.52 | -21.52 | PASS |
| Q6 | Day CM per order (INR) | 97.17 | 97.17 | PASS |
| Q7 | Worst Night CM city | Hyderabad | Hyderabad | PASS |
| Q7 | Worst Night CM/order (Hyderabad) | -52.14 | -52.14 | PASS |
| Q8 | Night repeat rate (%) | 85.7159 | 85.7159 | PASS |
| Q9 | Night refund rate (%) | 2.7188 | 2.7188 | PASS |
| Q9 | Day refund rate (%) | 1.8104 | 1.8104 | PASS |
| Q10 | Duplicate order rows removed | 3702 | 3702 | PASS |
| Q11 | Raw UTC rows | 102224 | 102224 | PASS |
| Q12 | Free delivery orders/user | 0.746706 | 0.746706 | PASS |
| Q12 | Control orders/user | 0.650129 | 0.650129 | PASS |
| Q12 | Experiment % lift | 14.855 | 14.855 | PASS |

---

## 6. Actionable Business Recommendations

1. **End Blanket Free Night Delivery; Introduce Basket-Gated Fee Waivers (`₹599+` or `₹649+`):**
   - *Evidence:* Blanket free delivery cut variable margin from **₹61.99** (`control`) to **₹37.26** (`free_delivery`) with zero AOV lift. Restoring the **₹25** delivery fee on sub-₹599 night baskets lowers store-night breakeven from **47.2** to **37.1** orders/store-night — immediately turning **Bengaluru (`44.96`)** and **Mumbai (`40.06`)** profitable.
2. **Consolidate Night Dark Stores in Hyderabad & Gurugram (4 → 2 Stores Each):**
   - *Evidence:* Hyderabad (`22.59` orders/store-night, `-₹52.14/order`) and Gurugram (`23.39` orders/store-night, `-₹50.65/order`) cannot absorb `₹2,300/night` across 4 stores each. Consolidating night coverage to **2 hub stores per city** doubles density to ~`45–47` orders/store-night and cuts fixed store overhead by **₹515,200** over 8 weeks (`50%` reduction), eliminating ~`₹50/order` in fixed overhead.
3. **Grow Night Basket Size (AOV `₹475` → `₹575+`) via Late-Night Bundles & Minimum Order Thresholds:**
   - *Evidence:* Night AOV trails daytime by **₹100.22** (`₹475.08` vs. `₹575.30`). Because rider (`₹58`) and packaging (`₹7`) are flat per order regardless of basket size, lifting Night AOV by `₹100` adds **+₹22/order** in gross margin at zero extra fulfillment cost.
4. **Audit Night Picking & Cold-Chain QA to Cut Night Refunds (`2.72%` → `<1.85%`):**
   - *Evidence:* Night orders deliver faster (`80.31%` on-time vs. `66.58%` day) yet suffer a **50% higher refund rate** (`2.7188%` vs. `1.8104%`, costing `₹378,998.28` in refunded GMV). Tightening night-shift packing checklists and SKU availability sync will recover ~`₹125,000+` in lost GMV.
5. **Leverage High Night Retention (`85.72%` Repeat Rate) with Paid Night Passes:**
   - *Evidence:* `7,687` of `8,968` night customers already repeat without permanent subsidies. Offer a paid **Night Owl Pass** (`₹99/month` for free delivery above `₹499`) to lock in high-frequency users while funding rider costs upfront.
