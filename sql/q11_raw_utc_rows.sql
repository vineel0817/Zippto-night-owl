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
