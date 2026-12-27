# Data quality audit - Zippto Night Owl

## Source scope

The supplied archive contains: cost_rider_by_hour.csv, cost_sheet.json, customers.csv, experiment_assignment.csv, orders.csv, riders.csv, stores.csv.
There is no separate items or promotions dimension. The orders table does include `promo_code`, `gmv`, and `discount`; SKU-level margin and richer promotion-mechanics analysis are not possible from these files.

## Before / after counts

| Issue | Before | After / fix |
|---|---:|---|
| Orders | 340,249 raw rows | 336,547 unique order IDs after deduplication |
| Duplicate order IDs | 3,702 groups / 7,404 rows in groups | Removed 3,702 excess duplicate rows after matching normalized timestamps and business fields |
| Exact duplicate rows | 1,133 | Included in duplicate-ID reconciliation |
| Cross-source duplicate groups | 1,547 | One canonical row retained; prefer app when matching app/legacy_pos copies agree |
| Same-source duplicate groups | 2,155 | One canonical row retained after attributes agree |
| City spellings | 13 raw labels; 102,359 rows used a non-canonical spelling/alias | Nine aliases mapped to four canonical cities; 0 unmapped rows |
| UTC timestamps | 102,224 raw rows ending in Z | Parsed as UTC, then converted to IST |
| Naive timestamps | 238,025 raw rows | Interpreted as IST for source_system=app |
| Test orders | 917 raw rows / 900 unique IDs | 900 unique test orders removed after deduplication |
| Negative-GMV refunds | 10,128 raw rows | All are REFUNDED; 10,005 clean refund rows retained as negative revenue adjustments |
| Cleaned dataset | - | 335,647 unique non-test rows; 316,981 delivered orders across the full 16-week source history |
| Refund linkage | 10,005 clean refund rows | Linked to original delivered orders by the `-R` order_id suffix; 0 orphaned refunds |

## Timestamp decision

All `app` rows have timezone-naive timestamps; all `legacy_pos` rows have a trailing Z. App timestamps are interpreted as IST; legacy_pos timestamps are parsed as UTC and converted to IST. Cross-source duplicate order IDs resolve to the same instant after this conversion. This prevents a 5 hour 30 minute shift from moving orders across the midnight boundary.

## Refund and cancellation treatment

Refund rows are negative-GMV records whose `order_id` ends in `-R`. Stripping that suffix matches every clean refund row to one delivered parent order. Refund revenue is assigned to the original order's city, date, hour band, experiment arm and Night/Day cohort. Refunds reverse net revenue but do not count as delivered orders and do not incur another rider or packaging cost. CANCELLED orders are not recognized as sales.

## Other handling and integrity

Test rows are removed after duplicate reconciliation. Missing promo_code means no promo. Missing delivered_minutes on non-delivered statuses are not imputed. Order city, customer city and store city agree after normalization; dimensions and hourly rider costs are checked with many-to-one joins.
