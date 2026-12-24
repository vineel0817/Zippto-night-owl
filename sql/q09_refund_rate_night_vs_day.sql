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
