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
