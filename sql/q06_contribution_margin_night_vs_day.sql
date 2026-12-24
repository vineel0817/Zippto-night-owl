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
