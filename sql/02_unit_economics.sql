-- M2: Unit economics by Night/Day, city, and hour band.
-- Run sql/00_create_views.sql first.
-- Refund rows are linked to their delivered parent by removing the '-R' suffix.
-- Parent order attributes determine the refund's original city, launch cohort, and hour band.

CREATE OR REPLACE TEMP VIEW m2_launched_delivered AS
SELECT *
FROM clean_orders
WHERE status = 'DELIVERED'
  AND CAST(local_dt AS TIMESTAMP) >= TIMESTAMP '2026-09-28 00:00:00';

CREATE OR REPLACE TEMP VIEW m2_linked_refunds AS
SELECT
    r.order_id AS refund_order_id,
    r.gmv AS refund_gmv,
    r.net_revenue AS refund_net_revenue,
    o.order_id AS parent_order_id,
    o.city_final AS parent_city,
    o.store_id AS parent_store_id,
    CAST(o.local_dt AS TIMESTAMP) AS parent_local_dt,
    o.hour_ist AS parent_hour_ist,
    o.hour_band AS parent_hour_band
FROM clean_orders r
JOIN clean_orders o
  ON regexp_replace(r.order_id, '-R$', '') = o.order_id
WHERE r.status = 'REFUNDED'
  AND o.status = 'DELIVERED'
  AND CAST(o.local_dt AS TIMESTAMP) >= TIMESTAMP '2026-09-28 00:00:00';

CREATE OR REPLACE TEMP VIEW m2_store_nights AS
SELECT s.store_id, s.city, CAST(days.day AS DATE) AS night_date
FROM stores s
CROSS JOIN generate_series(
    DATE '2026-09-28',
    (SELECT MAX(CAST(local_dt AS DATE)) FROM m2_launched_delivered),
    INTERVAL 1 DAY
) AS days(day)
WHERE s.night_enabled = TRUE;

-- 1. City x hour-band contribution margin per delivered order (all 24 combinations).
WITH city_hour_delivered AS (
    SELECT city_final AS city, hour_band,
           COUNT(DISTINCT order_id) AS delivered_orders,
           SUM(net_revenue) AS delivered_net_revenue,
           SUM(rider_cost) AS rider_cost,
           SUM(packaging_cost) AS packaging_cost
    FROM m2_launched_delivered
    GROUP BY city_final, hour_band
),
city_hour_refunds AS (
    SELECT parent_city AS city, parent_hour_band AS hour_band,
           COUNT(*) AS refund_rows,
           SUM(refund_net_revenue) AS refund_net_revenue
    FROM m2_linked_refunds
    GROUP BY parent_city, parent_hour_band
),
city_fixed AS (
    SELECT city, COUNT(*) * 2300.0 AS night_store_cost
    FROM m2_store_nights
    GROUP BY city
)
SELECT
    d.city,
    d.hour_band,
    d.delivered_orders,
    COALESCE(r.refund_rows, 0) AS refund_rows,
    d.delivered_net_revenue + COALESCE(r.refund_net_revenue, 0) AS net_revenue_after_refunds,
    d.rider_cost,
    d.packaging_cost,
    CASE WHEN d.hour_band = '00-03' THEN f.night_store_cost ELSE 0 END AS night_store_cost,
    (
      d.delivered_net_revenue + COALESCE(r.refund_net_revenue, 0)
      - d.rider_cost - d.packaging_cost
      - CASE WHEN d.hour_band = '00-03' THEN f.night_store_cost ELSE 0 END
    ) AS contribution_margin,
    (
      d.delivered_net_revenue + COALESCE(r.refund_net_revenue, 0)
      - d.rider_cost - d.packaging_cost
      - CASE WHEN d.hour_band = '00-03' THEN f.night_store_cost ELSE 0 END
    ) / NULLIF(d.delivered_orders, 0) AS contribution_margin_per_order
FROM city_hour_delivered d
LEFT JOIN city_hour_refunds r USING (city, hour_band)
JOIN city_fixed f USING (city)
ORDER BY d.city,
    CASE d.hour_band
      WHEN '00-03' THEN 1 WHEN '04-07' THEN 2 WHEN '08-11' THEN 3
      WHEN '12-15' THEN 4 WHEN '16-19' THEN 5 WHEN '20-23' THEN 6
    END;

-- 2. Overall Night and Day contribution margin per delivered order.
WITH delivered AS (
    SELECT
        CASE WHEN hour_ist BETWEEN 0 AND 3 THEN 'Night' ELSE 'Day' END AS time_band,
        COUNT(DISTINCT order_id) AS delivered_orders,
        SUM(net_revenue) AS delivered_net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost
    FROM m2_launched_delivered
    GROUP BY time_band
),
refunds AS (
    SELECT
        CASE WHEN parent_hour_ist BETWEEN 0 AND 3 THEN 'Night' ELSE 'Day' END AS time_band,
        SUM(refund_net_revenue) AS refund_net_revenue
    FROM m2_linked_refunds
    GROUP BY time_band
),
fixed AS (
    SELECT COUNT(*) * 2300.0 AS night_store_cost,
           COUNT(*) AS enabled_store_nights
    FROM m2_store_nights
)
SELECT
    d.time_band,
    d.delivered_orders,
    d.delivered_net_revenue + COALESCE(r.refund_net_revenue, 0) AS net_revenue_after_refunds,
    d.rider_cost,
    d.packaging_cost,
    CASE WHEN d.time_band = 'Night' THEN f.night_store_cost ELSE 0 END AS night_store_cost,
    (
      d.delivered_net_revenue + COALESCE(r.refund_net_revenue, 0)
      - d.rider_cost - d.packaging_cost
      - CASE WHEN d.time_band = 'Night' THEN f.night_store_cost ELSE 0 END
    ) AS contribution_margin,
    (
      d.delivered_net_revenue + COALESCE(r.refund_net_revenue, 0)
      - d.rider_cost - d.packaging_cost
      - CASE WHEN d.time_band = 'Night' THEN f.night_store_cost ELSE 0 END
    ) / NULLIF(d.delivered_orders, 0) AS contribution_margin_per_order,
    CASE WHEN d.time_band = 'Night' THEN f.enabled_store_nights ELSE 0 END AS enabled_store_nights_costed
FROM delivered d
LEFT JOIN refunds r USING (time_band)
CROSS JOIN fixed f
ORDER BY CASE WHEN d.time_band = 'Night' THEN 1 ELSE 2 END;

-- 3. Reconciliation: all enabled store-nights, explicitly including any with no deliveries.
WITH night_orders AS (
    SELECT store_id, CAST(local_dt AS DATE) AS night_date,
           COUNT(DISTINCT order_id) AS delivered_orders
    FROM m2_launched_delivered
    WHERE hour_ist BETWEEN 0 AND 3
    GROUP BY store_id, CAST(local_dt AS DATE)
)
SELECT
    COUNT(*) AS enabled_store_nights,
    COUNT(*) FILTER (WHERE COALESCE(n.delivered_orders, 0) = 0) AS zero_order_store_nights,
    COUNT(*) * 2300.0 AS total_night_store_cost
FROM m2_store_nights s
LEFT JOIN night_orders n
  ON s.store_id = n.store_id
 AND s.night_date = n.night_date;
