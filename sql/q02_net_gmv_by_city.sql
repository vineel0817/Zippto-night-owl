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
