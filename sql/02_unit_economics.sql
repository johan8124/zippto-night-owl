-- M2: Unit economics. Run sql/00_create_views.sql first.
-- Contribution margin is already materialized per row by src/run_analysis.py
-- using the supplied cost_sheet.json and rider-hour cost table.

-- 1. Overall Night Owl service economics for the exact eight-week window.
SELECT
    COUNT(DISTINCT CASE WHEN status = 'DELIVERED' THEN order_id END) AS delivered_night_orders,
    SUM(net_revenue) AS net_revenue_inr,
    SUM(rider_cost) AS rider_cost_inr,
    SUM(packaging_cost) AS packaging_cost_inr,
    SUM(store_cost_alloc) AS allocated_store_cost_inr,
    SUM(contribution_margin) AS contribution_margin_inr,
    SUM(contribution_margin) /
        NULLIF(COUNT(DISTINCT CASE WHEN status = 'DELIVERED' THEN order_id END), 0) AS cm_per_delivered_order_inr
FROM clean_orders
WHERE night_eligible;

-- 2. City-level Night Owl economics, including refund revenue reversals.
SELECT
    city_final AS city,
    COUNT(DISTINCT CASE WHEN status = 'DELIVERED' THEN order_id END) AS delivered_orders,
    COUNT(DISTINCT CASE WHEN status = 'REFUNDED' THEN order_id END) AS refund_rows,
    SUM(net_revenue) AS net_revenue_inr,
    SUM(rider_cost) AS rider_cost_inr,
    SUM(packaging_cost) AS packaging_cost_inr,
    SUM(store_cost_alloc) AS allocated_store_cost_inr,
    SUM(contribution_margin) AS contribution_margin_inr,
    SUM(contribution_margin) /
        NULLIF(COUNT(DISTINCT CASE WHEN status = 'DELIVERED' THEN order_id END), 0) AS cm_per_delivered_order_inr
FROM clean_orders
WHERE night_eligible
GROUP BY city_final
ORDER BY city_final;

-- 3. Six hour bands for the full eight-week company view.
SELECT
    hour_band,
    COUNT(DISTINCT CASE WHEN status = 'DELIVERED' THEN order_id END) AS delivered_orders,
    SUM(net_revenue) AS net_revenue_inr,
    SUM(rider_cost) AS rider_cost_inr,
    SUM(packaging_cost) AS packaging_cost_inr,
    SUM(store_cost_alloc) AS store_cost_inr,
    SUM(contribution_margin) AS contribution_margin_inr,
    SUM(contribution_margin) /
        NULLIF(COUNT(DISTINCT CASE WHEN status = 'DELIVERED' THEN order_id END), 0) AS cm_per_delivered_order_inr
FROM clean_orders
WHERE in_8wk_window
GROUP BY hour_band
ORDER BY hour_band;

-- 4. Explicit 00:00–04:00 non-enabled-store refunds kept out of Night Owl economics.
SELECT
    COUNT(*) AS non_enabled_night_refund_rows,
    SUM(net_revenue) AS net_revenue_adjustment_inr
FROM clean_orders
WHERE in_8wk_window
  AND hour_ist BETWEEN 0 AND 3
  AND NOT night_enabled
  AND status = 'REFUNDED';

-- 5. Break-even delivered orders per store-night based on observed city variable contribution.
-- Fixed night store cost is ₹2,300 per store-night. Current variable contribution/order
-- is (night net revenue - rider - packaging) / delivered night orders.
WITH city_variable AS (
    SELECT city_final,
           SUM(net_revenue - rider_cost - packaging_cost) /
             NULLIF(COUNT(DISTINCT CASE WHEN status = 'DELIVERED' THEN order_id END), 0) AS variable_contribution_per_order
    FROM clean_orders
    WHERE night_eligible
    GROUP BY city_final
)
SELECT city_final AS city,
       variable_contribution_per_order,
       2300.0 / NULLIF(variable_contribution_per_order, 0) AS break_even_deliveries_per_store_night
FROM city_variable
ORDER BY city;
