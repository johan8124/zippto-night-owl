-- M1: Reproducible quality checks. Run sql/00_create_views.sql first.

-- 1. Raw volume, unique IDs, and excess rows.
SELECT
    COUNT(*) AS raw_rows,
    COUNT(DISTINCT order_id) AS unique_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS excess_duplicate_rows
FROM raw_orders;

-- 2. Duplicate order IDs: verify duplicates before selecting a canonical record.
SELECT order_id, COUNT(*) AS copies,
       COUNT(DISTINCT customer_id) AS customers,
       COUNT(DISTINCT store_id) AS stores,
       COUNT(DISTINCT status) AS statuses,
       COUNT(DISTINCT gmv) AS gmvs
FROM raw_orders
GROUP BY order_id
HAVING COUNT(*) > 1
ORDER BY copies DESC, order_id;

-- 3. Raw city variants and counts.
SELECT city, COUNT(*) AS rows
FROM raw_orders
GROUP BY city
ORDER BY rows DESC;

-- 4. Timestamp conventions by source.
SELECT source_system,
       COUNT(*) AS rows,
       SUM(CASE WHEN RIGHT(CAST(created_at AS VARCHAR), 1) = 'Z' THEN 1 ELSE 0 END) AS explicit_utc_rows,
       SUM(CASE WHEN RIGHT(CAST(created_at AS VARCHAR), 1) <> 'Z' THEN 1 ELSE 0 END) AS naive_rows
FROM raw_orders
GROUP BY source_system;

-- 5. Negative GMV/refund consistency.
SELECT status,
       COUNT(*) AS rows,
       SUM(CASE WHEN gmv < 0 THEN 1 ELSE 0 END) AS negative_gmv_rows,
       SUM(CASE WHEN gmv < 0 AND status <> 'REFUNDED' THEN 1 ELSE 0 END) AS negative_gmv_non_refund_rows
FROM raw_orders
GROUP BY status
ORDER BY status;

-- 6. Test rows.
SELECT is_test, COUNT(*) AS rows, COUNT(DISTINCT order_id) AS order_ids
FROM raw_orders
GROUP BY is_test;

-- 7. Post-clean assertions: no duplicate order IDs, test orders, or unmapped cities.
SELECT
    COUNT(*) AS cleaned_rows,
    COUNT(DISTINCT order_id) AS unique_clean_order_ids,
    SUM(CASE WHEN is_test THEN 1 ELSE 0 END) AS test_rows_remaining,
    SUM(CASE WHEN city_final IS NULL THEN 1 ELSE 0 END) AS null_cities
FROM clean_orders;

-- 8. Status distribution after dedupe/test exclusion.
SELECT status, COUNT(DISTINCT order_id) AS orders
FROM clean_orders
GROUP BY status
ORDER BY status;

-- 9. Join coverage is enforced in Python with many-to-one validation and explicit null checks.
-- These SQL checks provide a second, independently inspectable check.
SELECT COUNT(*) AS unmatched_store_rows
FROM clean_orders c LEFT JOIN stores s USING (store_id)
WHERE s.store_id IS NULL;

SELECT COUNT(*) AS unmatched_customer_rows
FROM clean_orders c LEFT JOIN customers u USING (customer_id)
WHERE u.customer_id IS NULL;

SELECT COUNT(*) AS unmatched_assignment_rows
FROM clean_orders c LEFT JOIN experiment_assignment e USING (customer_id)
WHERE e.customer_id IS NULL;


-- 10. Refund linkage: every -R refund row must map to one delivered original order.
SELECT
    COUNT(*) AS clean_refund_rows,
    COUNT(o.order_id) AS refunds_with_delivered_parent,
    COUNT(*) - COUNT(o.order_id) AS orphan_refund_rows
FROM clean_orders r
LEFT JOIN clean_orders o
  ON regexp_replace(r.order_id, '-R$', '') = o.order_id
 AND o.status = 'DELIVERED'
WHERE r.status = 'REFUNDED';
