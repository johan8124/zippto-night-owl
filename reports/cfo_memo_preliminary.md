# CFO memo - final

**Decision:** Do not scale Zippto Night Owl unchanged or continue a blanket free-delivery waiver. Retain only a tightly controlled, high-density pilot while testing a paid or partially subsidized night fee and store-hour consolidation.

## Three pieces of evidence

1. **Night operations lose money after store fixed costs.** Across 29,343 delivered Night orders in the 56-day launch cohort, contribution margin is ₹-714,893, or ₹-24.36 per order. Fixed costs are ₹2,060,800 across 896 enabled store-nights; the average is 32.75 delivered orders per store-night versus approximately 48.8-51.3 deliveries per enabled store-night (about 49-51) required to break even by city.
2. **Free delivery increases ordering frequency, not conversion or basket size.** Night orders increase by +0.0966 per assigned customer (95% CI +0.0670 to +0.1262; p<0.001). Night conversion changes by +0.353 percentage points (95% CI -0.431 to +1.137; p=0.377), and night AOV changes by +₹0.99 (95% CI -₹4.21 to +₹5.93; p=0.696).
3. **Free delivery reduces variable contribution, while its frequency lift fades.** With refunds attributed to their original orders, night variable contribution falls by ₹12.73 per assigned user (95% CI -₹14.35 to -₹11.12; p<0.001). The fully allocated CM/user comparison is ₹19.43 lower (95% CI -₹20.81 to -₹18.05; p<0.001), but this is an allocation view of shared store-night costs, not an incremental fixed-cost effect because total store-night cost is unchanged under treatment. Week-8 order-frequency lift is approximately zero.

## Recommended action

Stop the blanket night fee waiver. Keep a controlled pilot only where density can approach the city's break-even level. Bengaluru is closest; Gurugram and Hyderabad are far below current required density. Test paid/partial fees and store-hour consolidation before expansion.

## Risks and caveats

- Refunds are explicitly linked to parent delivered orders by the `-R` order_id suffix and have been attributed to the parent's city and time bucket.
- No item-level table, acquisition cost, shrinkage, support cost or LTV data is supplied.
- Break-even assumes variable contribution per order remains stable as density changes.
- The forecast is an exploratory baseline, not a causal or guaranteed demand estimate.
