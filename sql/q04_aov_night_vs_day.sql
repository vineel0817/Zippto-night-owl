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
