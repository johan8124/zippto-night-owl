# AI judgment log

## Where AI helped

- Suggested reproducible Python/SQL pipeline structure, duplicate reconciliation checks, statistical tests, dashboard scaffolding and report organization.
- Helped inspect edge cases and identify when refund events need attribution to their delivered parent order.

## How outputs were checked

- Duplicate groups were checked on normalized timestamps and business attributes before deduplication.
- Every raw timestamp parsed; app timestamps were interpreted as IST and legacy_pos timestamps converted from UTC to IST.
- All 10,005 clean refund rows were linked to one delivered parent using the '-R' suffix; city, date, hour, experiment arm and refund-rate buckets use parent attributes.
- Recomputed the margin build-up from the provided 22% gross margin, delivery fee, hourly rider cost, ₹7 packaging and ₹2,300 per enabled store-night; all 896 store-nights were included.
- Experiment metrics use the customer as randomization unit, retain all 42,000 assigned users including zero-order users, and include baseline-adjusted HC3 checks.

## One place the first AI-assisted approach was wrong

The first generic timestamp parser assumed every timestamp was UTC. That would move app timestamps by 5 hours 30 minutes and misclassify the midnight window. Inspection showed app rows are timezone-naive IST and legacy_pos rows end in Z. The pipeline was corrected and validated against duplicate order matches.
A second first-pass accounting approach bucketed refund rows by refund-event timestamp. The challenge explicitly links refunds to the original order, so the analysis was corrected to strip the '-R' suffix and attribute the negative GMV/revenue to the original delivered order's city and Night/Day bucket.

## Human judgment and limits

AI cannot invent missing SKU economics, acquisition cost, shrinkage, support cost or lifetime value. Those missing dimensions are disclosed rather than imputed.
