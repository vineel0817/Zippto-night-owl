-- Q3: What share of orders since launch are night orders (%)?
-- Night = orders placed between 00:00 and 04:00 IST (order_hour_ist IN (0, 1, 2, 3)).
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS day_orders,
    COUNT(*) AS total_orders_since_launch,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_order_share_pct
FROM orders_delivered
WHERE is_since_launch = TRUE;
