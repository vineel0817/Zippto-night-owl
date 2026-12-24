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
