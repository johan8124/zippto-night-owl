# AI judgment log

## Where AI helped

- Suggested a reproducible pipeline structure, data-quality checks, customer-level experiment analysis, and dashboard metric definitions.
- Helped draft SQL and Python scaffolding and explain statistical test choices.

## How outputs were checked

- Reconciled duplicate order IDs after city normalization and source-aware timezone conversion; every duplicate group matched on business attributes and normalized timestamp.
- Checked every timestamp parsed, every city mapped, and every non-test order joined to customer, store, rider, hourly cost, and assignment dimensions.
- Recomputed contribution margin from the supplied JSON cost sheet and hourly rider-cost table; reconciled all 896 store-night allocations to ₹2,060,800.
- Used customer-level randomization units, zero-filled customers with no night orders, and added cluster bootstrap / baseline-adjusted sensitivity checks.

## One place the first AI-assisted approach was wrong

A generic first-pass parser treated every timestamp as UTC. That would shift the app's naive timestamps by 5 hours 30 minutes and misclassify the midnight window. Inspection showed all `app` rows are timezone-naive, all `legacy_pos` rows carry `Z`, and cross-source duplicate orders match exactly only when app timestamps are interpreted as IST and legacy timestamps as UTC. The pipeline was corrected and this convention is now asserted in code.

## Human judgment still required

The archive has no `original_order_id` on refund rows and no items/promotions dimensions. AI cannot reconstruct these missing relationships. They are documented as limitations rather than filled with invented values.
