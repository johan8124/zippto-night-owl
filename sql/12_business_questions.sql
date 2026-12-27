-- M3: Zippto Night Owl - 12 official business questions
-- Execute sql/00_create_views.sql first from the repository root in DuckDB.
-- Definitions:
--   Launch cohort: original delivered orders placed at/after 2026-09-28 00:00 IST.
--   Night: 00:00 <= IST hour < 04:00; Day: all other hours.
--   Delivered orders only are counted as orders. Refunds are separate negative rows
--   with order_id suffixed "-R"; join them to the delivered parent by stripping "-R".
--   All experiment denominators include every assigned customer, even zero-order users.

CREATE OR REPLACE TEMP VIEW q_launched_delivered AS
SELECT *
FROM clean_orders
WHERE status = 'DELIVERED'
  AND CAST(local_dt AS TIMESTAMP) >= TIMESTAMP '2026-09-28 00:00:00';

CREATE OR REPLACE TEMP VIEW q_refunds_linked AS
SELECT
    r.order_id AS refund_order_id,
    r.gmv AS refund_gmv,
    r.discount AS refund_discount,
    r.delivery_fee AS refund_delivery_fee,
    r.net_revenue AS refund_net_revenue,
    o.order_id AS parent_order_id,
    o.customer_id AS parent_customer_id,
    o.city_final AS parent_city,
    o.store_id AS parent_store_id,
    CAST(o.local_dt AS TIMESTAMP) AS parent_local_dt,
    o.hour_ist AS parent_hour_ist,
    o.hour_band AS parent_hour_band,
    o.experiment_group AS parent_experiment_group,
    o.night_enabled AS parent_night_enabled
FROM clean_orders r
JOIN clean_orders o
  ON regexp_replace(r.order_id, '-R$', '') = o.order_id
WHERE r.status = 'REFUNDED'
  AND o.status = 'DELIVERED';

CREATE OR REPLACE TEMP VIEW q_launch_refunds AS
SELECT *
FROM q_refunds_linked
WHERE parent_local_dt >= TIMESTAMP '2026-09-28 00:00:00';

CREATE OR REPLACE TEMP VIEW q_launch_calendar AS
SELECT CAST(day AS DATE) AS launch_date
FROM generate_series(
    DATE '2026-09-28',
    (SELECT MAX(CAST(local_dt AS DATE)) FROM q_launched_delivered),
    INTERVAL 1 DAY
) AS dates(day);

CREATE OR REPLACE TEMP VIEW q_store_nights AS
SELECT s.store_id, s.city, c.launch_date
FROM stores s
CROSS JOIN q_launch_calendar c
WHERE s.night_enabled = TRUE;

-- Q1. How many delivered orders are there after cleaning (all 16 weeks)?
SELECT
    COUNT(DISTINCT order_id) AS delivered_orders_all_16_weeks
FROM clean_orders
WHERE status = 'DELIVERED';

-- Q2. Net GMV (delivered GMV plus linked negative refund GMV) by city since launch; rank.
WITH delivered_city AS (
    SELECT city_final AS city, SUM(gmv) AS delivered_gmv
    FROM q_launched_delivered
    GROUP BY city_final
),
refund_city AS (
    SELECT parent_city AS city, SUM(refund_gmv) AS refund_gmv
    FROM q_launch_refunds
    GROUP BY parent_city
)
SELECT
    d.city,
    d.delivered_gmv,
    COALESCE(r.refund_gmv, 0) AS refund_gmv_negative,
    d.delivered_gmv + COALESCE(r.refund_gmv, 0) AS net_gmv,
    RANK() OVER (ORDER BY d.delivered_gmv + COALESCE(r.refund_gmv, 0) DESC) AS city_rank
FROM delivered_city d
LEFT JOIN refund_city r USING (city)
ORDER BY city_rank;

-- Q3. Share of delivered orders since launch placed at night (00:00-03:59 IST).
SELECT
    COUNT(*) FILTER (WHERE hour_ist BETWEEN 0 AND 3) AS night_delivered_orders,
    COUNT(*) AS all_delivered_orders_since_launch,
    100.0 * COUNT(*) FILTER (WHERE hour_ist BETWEEN 0 AND 3)
        / NULLIF(COUNT(*), 0) AS night_order_share_pct
FROM q_launched_delivered;

-- Q4. Gross-GMV AOV for delivered Night and Day orders since launch.
SELECT
    CASE WHEN hour_ist BETWEEN 0 AND 3 THEN 'Night' ELSE 'Day' END AS time_band,
    COUNT(DISTINCT order_id) AS delivered_orders,
    SUM(gmv) AS delivered_gmv,
    SUM(gmv) / NULLIF(COUNT(DISTINCT order_id), 0) AS aov_gmv
FROM q_launched_delivered
GROUP BY time_band
ORDER BY CASE WHEN time_band = 'Night' THEN 1 ELSE 2 END;

-- Q5. On-time percentage, using delivered orders with observed promised/actual minutes.
SELECT
    CASE WHEN hour_ist BETWEEN 0 AND 3 THEN 'Night' ELSE 'Day' END AS time_band,
    COUNT(*) AS delivered_orders,
    COUNT(*) FILTER (
        WHERE delivered_minutes IS NOT NULL
          AND promised_minutes IS NOT NULL
          AND delivered_minutes <= promised_minutes
    ) AS on_time_orders,
    100.0 * COUNT(*) FILTER (
        WHERE delivered_minutes IS NOT NULL
          AND promised_minutes IS NOT NULL
          AND delivered_minutes <= promised_minutes
    ) / NULLIF(COUNT(*) FILTER (
        WHERE delivered_minutes IS NOT NULL
          AND promised_minutes IS NOT NULL
    ), 0) AS on_time_pct
FROM q_launched_delivered
GROUP BY time_band
ORDER BY CASE WHEN time_band = 'Night' THEN 1 ELSE 2 END;

-- Q6. Contribution margin/order for Night and Day.
-- Night store costs explicitly include every enabled store x every calendar night,
-- including zero-order store-nights. Refund revenue follows the parent's time bucket.
WITH delivered_metrics AS (
    SELECT
        CASE WHEN hour_ist BETWEEN 0 AND 3 THEN 'Night' ELSE 'Day' END AS time_band,
        COUNT(DISTINCT order_id) AS delivered_orders,
        SUM(0.22 * (gmv - discount) + delivery_fee) AS delivered_net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost
    FROM q_launched_delivered
    GROUP BY time_band
),
refund_metrics AS (
    SELECT
        CASE WHEN parent_hour_ist BETWEEN 0 AND 3 THEN 'Night' ELSE 'Day' END AS time_band,
        SUM(0.22 * (refund_gmv - refund_discount) + refund_delivery_fee) AS refund_net_revenue
    FROM q_launch_refunds
    GROUP BY time_band
),
night_fixed AS (
    SELECT
        COUNT(*) AS enabled_store_nights,
        COUNT(*) FILTER (
            WHERE COALESCE(night_orders.delivered_orders, 0) = 0
        ) AS zero_order_store_nights,
        COUNT(*) * 2300.0 AS fixed_store_cost
    FROM q_store_nights sn
    LEFT JOIN (
        SELECT store_id, CAST(local_dt AS DATE) AS launch_date,
               COUNT(DISTINCT order_id) AS delivered_orders
        FROM q_launched_delivered
        WHERE hour_ist BETWEEN 0 AND 3
        GROUP BY store_id, CAST(local_dt AS DATE)
    ) night_orders
      ON sn.store_id = night_orders.store_id
     AND sn.launch_date = night_orders.launch_date
)
SELECT
    d.time_band,
    d.delivered_orders,
    d.delivered_net_revenue + COALESCE(r.refund_net_revenue, 0) AS net_revenue_after_refunds,
    d.rider_cost,
    d.packaging_cost,
    CASE WHEN d.time_band = 'Night' THEN f.fixed_store_cost ELSE 0 END AS night_store_cost,
    d.delivered_net_revenue + COALESCE(r.refund_net_revenue, 0)
       - d.rider_cost - d.packaging_cost
       - CASE WHEN d.time_band = 'Night' THEN f.fixed_store_cost ELSE 0 END AS contribution_margin,
    (
      d.delivered_net_revenue + COALESCE(r.refund_net_revenue, 0)
       - d.rider_cost - d.packaging_cost
       - CASE WHEN d.time_band = 'Night' THEN f.fixed_store_cost ELSE 0 END
    ) / NULLIF(d.delivered_orders, 0) AS contribution_margin_per_order,
    CASE WHEN d.time_band = 'Night' THEN f.enabled_store_nights ELSE 0 END AS store_nights_costed,
    CASE WHEN d.time_band = 'Night' THEN f.zero_order_store_nights ELSE 0 END AS zero_order_store_nights
FROM delivered_metrics d
LEFT JOIN refund_metrics r USING (time_band)
CROSS JOIN night_fixed f
ORDER BY CASE WHEN d.time_band = 'Night' THEN 1 ELSE 2 END;

-- Q7. City with the most negative night contribution margin per delivered Night order.
WITH city_delivered AS (
    SELECT city_final AS city,
           COUNT(DISTINCT order_id) AS delivered_orders,
           SUM(0.22 * (gmv - discount) + delivery_fee) AS delivered_net_revenue,
           SUM(rider_cost) AS rider_cost,
           SUM(packaging_cost) AS packaging_cost
    FROM q_launched_delivered
    WHERE hour_ist BETWEEN 0 AND 3
    GROUP BY city_final
),
city_refunds AS (
    SELECT parent_city AS city,
           SUM(0.22 * (refund_gmv - refund_discount) + refund_delivery_fee) AS refund_net_revenue
    FROM q_launch_refunds
    WHERE parent_hour_ist BETWEEN 0 AND 3
    GROUP BY parent_city
),
city_fixed AS (
    -- Use the explicit store-night calendar so empty store-nights are costed too.
    SELECT city, COUNT(*) * 2300.0 AS night_store_cost
    FROM q_store_nights
    GROUP BY city
)
SELECT
    d.city,
    d.delivered_orders,
    d.delivered_net_revenue + COALESCE(r.refund_net_revenue, 0)
       - d.rider_cost - d.packaging_cost - f.night_store_cost AS contribution_margin,
    (
      d.delivered_net_revenue + COALESCE(r.refund_net_revenue, 0)
       - d.rider_cost - d.packaging_cost - f.night_store_cost
    ) / NULLIF(d.delivered_orders, 0) AS contribution_margin_per_night_order
FROM city_delivered d
LEFT JOIN city_refunds r USING (city)
JOIN city_fixed f USING (city)
ORDER BY contribution_margin_per_night_order ASC
LIMIT 1;

-- Q8. Night repeat rate: customers with 2+ delivered Night orders / customers with >=1.
WITH night_customer_orders AS (
    SELECT customer_id, COUNT(DISTINCT order_id) AS night_orders
    FROM q_launched_delivered
    WHERE hour_ist BETWEEN 0 AND 3
    GROUP BY customer_id
)
SELECT
    COUNT(*) FILTER (WHERE night_orders >= 1) AS night_customers,
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_night_customers,
    100.0 * COUNT(*) FILTER (WHERE night_orders >= 2)
      / NULLIF(COUNT(*) FILTER (WHERE night_orders >= 1), 0) AS night_repeat_rate_pct
FROM night_customer_orders;

-- Q9. Refunded GMV as a percentage of delivered GMV; refund rows attributed to parent.
WITH delivered_gmv AS (
    SELECT
        CASE WHEN hour_ist BETWEEN 0 AND 3 THEN 'Night' ELSE 'Day' END AS time_band,
        SUM(gmv) AS delivered_gmv
    FROM q_launched_delivered
    GROUP BY time_band
),
refund_gmv AS (
    SELECT
        CASE WHEN parent_hour_ist BETWEEN 0 AND 3 THEN 'Night' ELSE 'Day' END AS time_band,
        -SUM(refund_gmv) AS refunded_gmv
    FROM q_launch_refunds
    GROUP BY time_band
)
SELECT
    d.time_band,
    d.delivered_gmv,
    COALESCE(r.refunded_gmv, 0) AS refunded_gmv,
    100.0 * COALESCE(r.refunded_gmv, 0) / NULLIF(d.delivered_gmv, 0) AS refund_rate_pct
FROM delivered_gmv d
LEFT JOIN refund_gmv r USING (time_band)
ORDER BY CASE WHEN d.time_band = 'Night' THEN 1 ELSE 2 END;

-- Q10. Number of extra duplicate order rows removed during deduplication.
SELECT
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_rows_removed
FROM raw_orders;

-- Q11. Raw rows with explicit UTC timestamps (trailing Z).
SELECT
    COUNT(*) FILTER (WHERE right(trim(CAST(created_at AS VARCHAR)), 1) = 'Z')
      AS raw_utc_timestamp_rows
FROM raw_orders;

-- Q12. Night orders per assigned user by experiment arm and relative lift.
-- Every assigned customer remains in the denominator, including zero-order customers.
WITH night_orders_by_user AS (
    SELECT customer_id, COUNT(DISTINCT order_id) AS night_orders
    FROM q_launched_delivered
    WHERE hour_ist BETWEEN 0 AND 3
    GROUP BY customer_id
),
assigned AS (
    SELECT
        a.customer_id,
        a.experiment_group,
        COALESCE(n.night_orders, 0) AS night_orders
    FROM experiment_assignment a
    LEFT JOIN night_orders_by_user n USING (customer_id)
),
arm_means AS (
    SELECT
        experiment_group,
        COUNT(DISTINCT customer_id) AS assigned_users,
        SUM(night_orders) AS night_orders,
        AVG(night_orders) AS night_orders_per_assigned_user
    FROM assigned
    GROUP BY experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    night_orders,
    night_orders_per_assigned_user,
    100.0 * (
        MAX(CASE WHEN experiment_group = 'free_delivery'
                 THEN night_orders_per_assigned_user END) OVER ()
        / NULLIF(MAX(CASE WHEN experiment_group = 'control'
                          THEN night_orders_per_assigned_user END) OVER (), 0)
        - 1
    ) AS free_delivery_relative_lift_pct
FROM arm_means
ORDER BY CASE WHEN experiment_group = 'control' THEN 1 ELSE 2 END;
