-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT
    COUNT(*) AS delivered_orders_count,
    MIN(order_date_ist) AS first_order_date_ist,
    MAX(order_date_ist) AS last_order_date_ist
FROM orders_delivered;
