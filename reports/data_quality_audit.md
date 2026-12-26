# Data quality audit — Zippto Night Owl

## Scope and files

The archive contains: cost_rider_by_hour.csv, cost_sheet.json, customers.csv, experiment_assignment.csv, orders.csv, riders.csv, stores.csv.
The brief mentions separate items and promotions tables, but this archive contains neither. The orders table has `promo_code`, `gmv`, and `discount`; item-level and promotion-dimension analysis cannot be completed from this delivery.

## Before/after counts

| Check | Before | After / action |
|---|---:|---|
| Orders rows | 340,249 | 336,547 after order_id deduplication |
| Duplicate order IDs | 3,702 groups / 7,404 rows | Removed 3,702 extra rows after reconciliation |
| Exact duplicate rows | 1,133 | Included in duplicate-order removal |
| Cross-source duplicate groups | 1,547 | Kept one canonical copy (app preferred) |
| Same-source duplicate groups | 2,155 | Kept one canonical copy |
| Test rows | 917 raw rows | 900 unique test orders removed after dedup |
| Negative GMV rows | 10,128 | All are REFUNDED; kept as negative revenue adjustments |
| City spellings | 13 | Mapped to four canonical cities; 0 unmapped rows |
| UTC explicit timestamps | 102,224 | Converted from UTC to IST |
| Naive timestamps | 238,025 | Interpreted as IST based on `source_system=app` |
| Final cleaned orders | — | 335,647 unique non-test order IDs |

## Timestamp decision

All `app` records use timezone-naive timestamps; all `legacy_pos` records carry a trailing `Z`. App timestamps are interpreted as IST, while legacy timestamps are parsed as UTC and converted to IST. Duplicate order IDs across the two systems resolve to the same instant after this conversion. This is materially important for the 00:00–04:00 window.

## Refund and cancellation treatment

All negative-GMV rows are marked REFUNDED. They are retained as negative net-revenue adjustments, but are not counted as delivered orders and do not receive a second rider or packaging charge in this data model. CANCELLED orders are not recognized as sales. Refund rows do not carry a separate original_order_id, so the original delivery-hour cannot be independently recovered; refund-hour attribution is therefore a stated limitation.

## Referential integrity

After removing test records, every order joins to customer, store, rider, hourly rider-cost, and experiment-assignment data. The order city, customer city, and store city agree after canonicalization. The 917 raw test rows use a synthetic test customer and are excluded before analysis.

## Other non-fatal nulls

Missing `promo_code` values represent orders without a promo. Missing `delivered_minutes` values occur on non-delivered statuses (cancelled/refunded), so they are not imputed for on-time calculations.
