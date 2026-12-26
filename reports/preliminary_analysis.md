# Preliminary analysis — Zippto Night Owl

**Analysis window:** 28 Sep 2026 through 22 Nov 2026 inclusive (56 complete days). The 36 trailing rows at/after 23 Nov 00:00 IST are excluded from the 8-week experiment window.

## Unit economics

The supplied cost sheet defines net revenue as 22% × (GMV − discount) + delivery fee. Rider costs are joined by IST hour, packaging is ₹7 per delivered order, and night-store cost is ₹2,300 per enabled store per night. Each store-night's fixed cost is allocated over that store-night's delivered night orders. There are 16 enabled stores × 56 nights = 896 store-nights, and every store-night has at least one delivered night order.

| Metric | Result |
|---|---:|
| Eligible delivered night orders | 29,343 |
| Night net revenue after eligible refund adjustments | ₹3,273,111 |
| Rider cost | ₹1,701,894 |
| Packaging cost | ₹205,401 |
| Night store fixed cost | ₹2,060,800 |
| Contribution margin | ₹-694,984 |
| Contribution margin per delivered night order | ₹-23.68 |
| Average delivered night orders per store-night | 32.75 |

### Night contribution margin by city

| city      |   night_delivered_orders |   orders_per_store_night |   contribution_margin_inr |   contribution_margin_per_delivered_order_inr |   break_even_deliveries_per_store_night |
|:----------|-------------------------:|-------------------------:|--------------------------:|----------------------------------------------:|----------------------------------------:|
| Bengaluru |                    10070 |                    44.96 |                  -41909.6 |                                         -4.16 |                                   48.94 |
| Gurugram  |                     5239 |                    23.39 |                 -276389   |                                        -52.76 |                                   50.46 |
| Hyderabad |                     5061 |                    22.59 |                 -275577   |                                        -54.45 |                                   48.58 |
| Mumbai    |                     8973 |                    40.06 |                 -101109   |                                        -11.27 |                                   49.84 |

The variable contribution before fixed store cost is positive, but it does not cover the fixed store-night cost at current order density. Indicative break-even volumes are shown by city; they assume variable contribution per order remains stable as volume scales.

### Contribution margin by hour band

| hour_band   |   delivered_orders |   contribution_margin_inr |   contribution_margin_per_delivered_order_inr |
|:------------|-------------------:|--------------------------:|----------------------------------------------:|
| 00-03       |              29343 |         -694984           |                                        -23.68 |
| 04-07       |               4329 |          333125           |                                         76.95 |
| 08-11       |              26216 |               2.53065e+06 |                                         96.53 |
| 12-15       |              30504 |               2.98097e+06 |                                         97.72 |
| 16-19       |              43957 |               4.20949e+06 |                                         95.76 |
| 20-23       |              39377 |               3.67313e+06 |                                         93.28 |

There are 619 additional 00:00–04:00 refund rows at stores not marked night-enabled (negative net-revenue adjustment ₹47,820). They are excluded from the Night Owl service margin because no night service is enabled at those stores; they are shown separately rather than attributed to Night Owl operations.

## Free-delivery experiment

Randomization unit: customer. All 42,000 customers have exactly one assignment, dated 28 Sep 2026. The primary exposure window is the 56-day period after assignment. Night outcomes are successful deliveries from 00:00–04:00 IST at night-enabled stores. All assigned customers, including zero-order users, remain in the denominator. Confidence intervals for AOV and CM/order use customer-cluster bootstrap resampling; conversion uses a two-proportion test; per-customer outcomes use Welch tests. A baseline-adjusted HC3 regression is included as a sensitivity check.

### Arm summaries

| experiment_group   |   assigned_users |   night_converted_users |   night_conversion_pct |   night_attempt_conversion_pct |   night_delivered_orders |   night_delivered_orders_per_assigned_user |   night_aov_gmv_inr |   night_contribution_margin_total_inr |   night_contribution_margin_per_user_inr |   night_contribution_margin_per_delivered_order_inr |   night_variable_contribution_per_user_inr |   all_conversion_pct |   all_delivered_orders_per_assigned_user |   all_aov_gmv_inr |   day_delivered_orders_per_assigned_user |
|:-------------------|-----------------:|------------------------:|-----------------------:|-------------------------------:|-------------------------:|-------------------------------------------:|--------------------:|--------------------------------------:|-----------------------------------------:|----------------------------------------------------:|-------------------------------------------:|---------------------:|-----------------------------------------:|------------------:|-----------------------------------------:|
| control            |            20902 |                    4426 |                 21.175 |                         23.031 |                    13589 |                                      0.65  |             474.543 |                               -146521 |                                   -7.01  |                                             -10.782 |                                     38.694 |               89.456 |                                    4.071 |           558.148 |                                    3.421 |
| free_delivery      |            21098 |                    4542 |                 21.528 |                         23.012 |                    15754 |                                      0.747 |             475.536 |                               -548464 |                                  -25.996 |                                             -34.814 |                                     26.402 |               89.497 |                                    4.201 |           558.588 |                                    3.454 |

### Treatment effects (free delivery minus control)

| metric                                        | method                                                               |   treatment_minus_control |   ci95_low |   ci95_high |   p_value | unit                            |
|:----------------------------------------------|:---------------------------------------------------------------------|--------------------------:|-----------:|------------:|----------:|:--------------------------------|
| Night successful conversion                   | two-proportion z test                                                |                   0.00353 |   -0.00431 |     0.01137 |   0.37726 | percentage points as proportion |
| All-order successful conversion               | two-proportion z test                                                |                   0.00041 |   -0.00546 |     0.00628 |   0.89089 | percentage points as proportion |
| Night order attempts conversion               | two-proportion z test                                                |                  -0.0002  |   -0.00825 |     0.00786 |   0.96189 | percentage points as proportion |
| Night delivered orders per assigned user      | Welch t test                                                         |                   0.09658 |    0.06696 |     0.12619 |   0       | orders / assigned user          |
| All delivered orders per assigned user        | Welch t test                                                         |                   0.12921 |    0.06353 |     0.19488 |   0.00012 | orders / assigned user          |
| Day delivered orders per assigned user        | Welch t test                                                         |                   0.03263 |   -0.02598 |     0.09124 |   0.27517 | orders / assigned user          |
| Night variable contribution per assigned user | Welch t test; before allocated store fixed cost                      |                 -12.2925  |  -13.9877  |   -10.5972  |   0       | INR / assigned user             |
| Contribution margin per assigned user         | Welch t test; includes eligible refund rows and allocated fixed cost |                 -18.9861  |  -20.3381  |   -17.6342  |   0       | INR / assigned user             |
| Night AOV                                     | customer-cluster bootstrap ratio                                     |                   0.99322 |   -4.21196 |     5.93293 |   0.696   | INR / delivered order           |
| All-order AOV                                 | customer-cluster bootstrap ratio                                     |                   0.44049 |   -2.01709 |     3.02064 |   0.753   | INR / delivered order           |
| Night contribution margin per delivered order | customer-cluster bootstrap ratio; includes eligible refund rows      |                 -24.032   |  -25.5881  |   -22.4139  |   0.001   | INR / delivered order           |

### Randomization checks

| check                                |      control |   free_delivery |   difference_treatment_minus_control |    p_value | note                                                                |
|:-------------------------------------|-------------:|----------------:|-------------------------------------:|-----------:|:--------------------------------------------------------------------|
| Assignment ratio                     | 20902        |    21098        |                           0.00233333 | 0.338879   | 50:50 split check                                                   |
| City distribution                    |   nan        |      nan        |                         nan          | 0.492489   | Pearson chi-square across customer profile city                     |
| Signup tenure in days                |   256.569    |      253.617    |                          -2.95163    | 0.00884705 | Standardized mean difference = -0.0256; small practical difference  |
| Pre-period delivered orders per user |     3.41412  |        3.40757  |                          -0.00654887 | 0.825681   | 8-week pre-assignment period                                        |
| Pre-period delivered conversion      |     0.857669 |        0.868187 |                           0.0105174  | 0.00172623 | Small absolute imbalance; adjust for baseline in sensitivity models |

A small pre-period conversion imbalance is statistically detectable; baseline order frequency is balanced, city mix is balanced, and signup-tenure standardized mean difference is small. The main conversion/frequency/margin conclusions are also checked with baseline-adjusted models.

### Weekly novelty pattern

|   week |   control_orders_per_user |   treatment_orders_per_user |   lift_pct |   ci95_low |   ci95_high |   p_value |
|-------:|--------------------------:|----------------------------:|-----------:|-----------:|------------:|----------:|
|      1 |                   0.07937 |                     0.1084  |   36.5735  |    0.02224 |     0.03582 |   0       |
|      2 |                   0.07889 |                     0.10034 |   27.1882  |    0.01491 |     0.02799 |   0       |
|      3 |                   0.08511 |                     0.09536 |   12.0466  |    0.00365 |     0.01685 |   0.00233 |
|      4 |                   0.07904 |                     0.09044 |   14.4234  |    0.00511 |     0.01769 |   0.00038 |
|      5 |                   0.08014 |                     0.0883  |   10.1906  |    0.00185 |     0.01448 |   0.01123 |
|      6 |                   0.08148 |                     0.09167 |   12.5093  |    0.00381 |     0.01657 |   0.00175 |
|      7 |                   0.08186 |                     0.08797 |    7.46685 |   -0.00031 |     0.01253 |   0.06195 |
|      8 |                   0.08425 |                     0.08423 |   -0.02886 |   -0.00632 |     0.00627 |   0.99396 |

The treatment frequency effect starts strongly and declines to approximately zero by week 8. This is consistent with novelty decay rather than a durable conversion lift.

The broader customer-level outcomes reinforce the distinction between conversion and frequency: all-order conversion is 89.456% in control and 89.497% in treatment, a +0.041 percentage-point difference (95% CI −0.546 to +0.628 pp; p=0.891). All-hour delivered orders rise by +0.129 per assigned customer (95% CI +0.064 to +0.195; p<0.001), while all-order AOV changes by only +₹0.44 (95% CI −₹2.02 to +₹3.02; p=0.753). The treatment therefore increases ordering frequency rather than the share of customers who convert or spend per order.

Importantly, the margin penalty is not merely an artifact of allocating the fixed store-night cost. Before allocating that fixed cost, night variable contribution is ₹38.69 per control customer versus ₹26.40 per free-delivery customer: a treatment effect of −₹12.29 per assigned customer (95% CI −₹13.99 to −₹10.60; p<0.001). After allocating fixed store-night cost and including eligible refund reversals, the effect is −₹18.99 per assigned customer (95% CI −₹20.34 to −₹17.63; p<0.001). Baseline-adjusted HC3 estimates remain similar: +0.0966 night orders per customer and −₹12.31 variable contribution / −₹19.23 fully allocated CM per customer. The conversion conclusion remains non-significant after adjustment.

## Bonus: daytime behavior

In the post-launch window, night buyers averaged 3.439 daytime delivered orders and non-night buyers averaged 3.437. This is descriptive, not causal. The randomized treatment effect on daytime orders per assigned customer is +0.033 orders (95% CI approximately −0.026 to +0.091; p≈0.275), so there is no clear evidence that the night free-delivery treatment creates incremental daytime ordering.

## Decision direction (preliminary)

Do not roll out blanket free delivery or expand the current 00:00–04:00 model unchanged. The observed night-service unit economics are negative after the fixed store-night cost, and the fee waiver materially worsens contribution margin. Consider a tightly targeted operational/pricing test in higher-density locations, with Bengaluru closest to break-even, and require a plan to reach roughly 49–50 delivered orders per store-night before scaling.

## Limitations

1. The archive has no separate items or promotions dimension; SKU-level margin and richer promo attribution are unavailable.
2. Refund rows have no original-order reference. Negative GMV is retained as a reversal, but its original purchase hour cannot be verified.
3. No customer acquisition cost, inventory waste/shrinkage, support cost, or lifetime-value data is supplied; 'habit' is assessed only through observed repeat frequency and daytime behavior.
4. Break-even volume assumes marginal contribution per order stays stable as volume scales.
5. The 12 exact business-question prompts were not present in the supplied text or ZIP. They must be added before the M3 answer table and final memo can be considered complete.
