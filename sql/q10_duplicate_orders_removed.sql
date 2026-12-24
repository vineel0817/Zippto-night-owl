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
