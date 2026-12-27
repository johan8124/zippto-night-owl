-- M4: Customer-randomized experiment. Run sql/00_create_views.sql first.
-- Python's src/run_analysis.py computes confidence intervals, p-values, bootstrap
-- intervals, and HC3-adjusted sensitivity estimates. Refunds are linked to parent
-- delivered orders by stripping '-R' before Night/Day, city, and margin attribution.
-- SQL below exposes the corrected customer-level arm inputs.

-- 1. Assignment ratio and unique assignment count.
SELECT experiment_group, COUNT(DISTINCT customer_id) AS assigned_customers
FROM experiment_assignment
GROUP BY experiment_group
ORDER BY experiment_group;

-- 2. Customer-level experiment outcomes, including zero-order customers.
SELECT
    experiment_group,
    COUNT(*) AS assigned_customers,
    AVG(CASE WHEN night_delivered > 0 THEN 1.0 ELSE 0.0 END) AS night_conversion,
    AVG(night_delivered) AS night_delivered_orders_per_user,
    AVG(day_delivered) AS daytime_orders_per_user,
    AVG(night_contribution_margin) AS night_contribution_margin_per_user,
    AVG(pre_orders) AS pre_period_orders_per_user,
    AVG(pre_buyer) AS pre_period_conversion
FROM customer_experiment_metrics
GROUP BY experiment_group
ORDER BY experiment_group;

-- 3. Compliance: delivery fee actually charged for successful or cancelled eligible attempts.
SELECT
    experiment_group,
    status,
    delivery_fee,
    COUNT(DISTINCT order_id) AS eligible_attempts
FROM clean_orders
WHERE in_8wk_window
  AND hour_ist BETWEEN 0 AND 3
  AND night_enabled
  AND status IN ('DELIVERED', 'CANCELLED')
GROUP BY experiment_group, status, delivery_fee
ORDER BY experiment_group, status, delivery_fee;

-- 4. Weekly delivered orders per assigned customer. The denominator is every assigned user,
-- including zero-order customers, not only customers who ordered that week.
WITH weeks AS (
    SELECT range AS week_index
    FROM range(1, 9)
), assigned AS (
    SELECT customer_id, experiment_group FROM experiment_assignment
), customer_weeks AS (
    SELECT a.customer_id, a.experiment_group, w.week_index
    FROM assigned a CROSS JOIN weeks w
), weekly_orders AS (
    SELECT customer_id, week_index_from_launch AS week_index,
           COUNT(DISTINCT order_id) AS delivered_orders
    FROM clean_orders
    WHERE in_8wk_window AND night_eligible AND status = 'DELIVERED'
    GROUP BY customer_id, week_index_from_launch
)
SELECT cw.experiment_group, cw.week_index,
       AVG(COALESCE(wo.delivered_orders, 0)) AS orders_per_assigned_customer,
       SUM(COALESCE(wo.delivered_orders, 0)) AS total_orders,
       COUNT(*) AS assigned_customers
FROM customer_weeks cw
LEFT JOIN weekly_orders wo USING (customer_id, week_index)
GROUP BY cw.experiment_group, cw.week_index
ORDER BY cw.week_index, cw.experiment_group;
