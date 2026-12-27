# Zippto Night Owl - Final analysis findings

**Launch cohort:** original orders placed from 28 Sep 2026 00:00 IST onward. The observed 56 complete launch dates are 28 Sep-22 Nov 2026. Refund rows are linked back to their original delivered order using the `-R` order_id suffix, including refund events posted after the 56-day order window.

## M2 - Unit economics

Net revenue = 22% x (GMV - discount) + delivery fee. Contribution margin = net revenue - rider cost - packaging - night store cost. Rider costs are joined by original order's IST hour; packaging is ₹7 per delivered order; night store cost is ₹2,300 for every night-enabled store-night. All 16 enabled stores are costed across all 56 nights (896 store-nights), including zero-order nights. In this dataset all 896 store-nights have at least one delivered order, so zero-order store-nights = 0.

| Night metric | Result |
|---|---:|
| Delivered Night orders | 29,343 |
| Net revenue after linked refunds | ₹3,253,201.95 |
| Rider cost | ₹1,701,894.00 |
| Packaging cost | ₹205,401.00 |
| Fixed night store cost (896 store-nights) | ₹2,060,800.00 |
| Variable contribution before store fixed cost | ₹1,345,906.95 |
| Contribution margin | ₹-714,893.05 |
| CM per delivered Night order | ₹-24.36 |

The night service has positive variable contribution before fixed store costs, but current density does not cover the fixed cost. This is contribution margin under the supplied cost sheet, not fully loaded company profit.

### Night contribution margin by city

| city      |   night_delivered_orders |   orders_per_store_night |   contribution_margin_inr |   contribution_margin_per_delivered_order_inr |   break_even_deliveries_per_store_night |
|:----------|-------------------------:|-------------------------:|--------------------------:|----------------------------------------------:|----------------------------------------:|
| Bengaluru |                    10070 |                    44.96 |                  -47252.9 |                                         -4.69 |                                   49.49 |
| Gurugram  |                     5239 |                    23.39 |                 -280222   |                                        -53.49 |                                   51.28 |
| Hyderabad |                     5061 |                    22.59 |                 -276700   |                                        -54.67 |                                   48.81 |
| Mumbai    |                     8973 |                    40.06 |                 -110718   |                                        -12.34 |                                   51.02 |

### Contribution margin per order by city and hour band (INR)

| city      |   00-03 |   04-07 |   08-11 |   12-15 |   16-19 |   20-23 |
|:----------|--------:|--------:|--------:|--------:|--------:|--------:|
| Bengaluru |   -4.69 |   98.93 |   94.77 |   97.3  |   94.59 |   92.24 |
| Gurugram  |  -53.49 |   93.37 |   96.03 |   96.5  |   96.15 |   93.3  |
| Hyderabad |  -54.67 |   98.57 |   93.8  |   95.84 |   95.73 |   93.61 |
| Mumbai    |  -12.34 |   94.09 |   95.58 |   96.02 |   95.15 |   93.15 |

Night CM is negative in each city. Hyderabad has the most negative night contribution margin per delivered order after linking refunds to the original order.

### Contribution by hour band

| hour_band   |   delivered_orders |   contribution_margin_inr |   contribution_margin_per_delivered_order_inr |
|:------------|-------------------:|--------------------------:|----------------------------------------------:|
| 00-03       |              29343 |         -714893           |                                        -24.36 |
| 04-07       |               4329 |          417121           |                                         96.36 |
| 08-11       |              26216 |               2.49216e+06 |                                         95.06 |
| 12-15       |              30504 |               2.94366e+06 |                                         96.5  |
| 16-19       |              43957 |               4.18656e+06 |                                         95.24 |
| 20-23       |              39377 |               3.65998e+06 |                                         92.95 |

## M4 - Free-delivery experiment

The randomization unit is the customer. All 42,000 assigned customers are included, including zero-order customers. Order frequency and conversion use delivered orders in the 56-day cohort. Refund revenue is attached to its original delivered order before calculating margin outcomes. Night = 00:00-04:00 IST; the delivered night orders all occur at night-enabled stores.

### Arm summaries

| experiment_group   |   assigned_users |   night_converted_users |   night_conversion_pct |   night_attempt_conversion_pct |   night_delivered_orders |   night_delivered_orders_per_assigned_user |   night_aov_gmv_inr |   night_contribution_margin_total_inr |   night_contribution_margin_per_user_inr |   night_contribution_margin_per_delivered_order_inr |   night_variable_contribution_per_user_inr |   all_conversion_pct |   all_delivered_orders_per_assigned_user |   all_aov_gmv_inr |   day_delivered_orders_per_assigned_user |
|:-------------------|-----------------:|------------------------:|-----------------------:|-------------------------------:|-------------------------:|-------------------------------------------:|--------------------:|--------------------------------------:|-----------------------------------------:|----------------------------------------------------:|-------------------------------------------:|---------------------:|-----------------------------------------:|------------------:|-----------------------------------------:|
| control            |            20902 |                    4426 |                 21.175 |                         21.333 |                    13589 |                                      0.65  |             474.543 |                               -151791 |                                   -7.262 |                                             -11.17  |                                     38.442 |               89.456 |                                    4.071 |           558.148 |                                    3.421 |
| free_delivery      |            21098 |                    4542 |                 21.528 |                         21.637 |                    15754 |                                      0.747 |             475.536 |                               -563102 |                                  -26.69  |                                             -35.743 |                                     25.708 |               89.497 |                                    4.201 |           558.588 |                                    3.454 |

### Treatment effects (free delivery minus control)

| metric                                        | method                                                             |   treatment_minus_control |   ci95_low |   ci95_high |   p_value | unit                            |
|:----------------------------------------------|:-------------------------------------------------------------------|--------------------------:|-----------:|------------:|----------:|:--------------------------------|
| Night successful conversion                   | two-proportion z test                                              |                   0.00353 |   -0.00431 |     0.01137 |   0.37726 | percentage points as proportion |
| All-order successful conversion               | two-proportion z test                                              |                   0.00041 |   -0.00546 |     0.00628 |   0.89089 | percentage points as proportion |
| Night order attempts conversion               | two-proportion z test                                              |                   0.00304 |   -0.00481 |     0.0109  |   0.44783 | percentage points as proportion |
| Night delivered orders per assigned user      | Welch t test                                                       |                   0.09658 |    0.06696 |     0.12619 |   0       | orders / assigned user          |
| All delivered orders per assigned user        | Welch t test                                                       |                   0.12921 |    0.06353 |     0.19488 |   0.00012 | orders / assigned user          |
| Day delivered orders per assigned user        | Welch t test                                                       |                   0.03263 |   -0.02598 |     0.09124 |   0.27517 | orders / assigned user          |
| Night variable contribution per assigned user | Welch t test; refunds attributed to original night order           |                 -12.7341  |  -14.3469  |   -11.1213  |   0       | INR / assigned user             |
| Allocated CM per assigned user (shared fixed-cost view) | Welch t test; linked refunds and allocated store-night fixed costs |          -19.4278  |  -20.8073  |   -18.0483  |   0       | INR / assigned user             |
| Night AOV                                     | customer-cluster bootstrap ratio                                   |                   0.99322 |   -4.21196 |     5.93293 |   0.696   | INR / delivered order           |
| All-order AOV                                 | customer-cluster bootstrap ratio                                   |                   0.44049 |   -2.01709 |     3.02064 |   0.753   | INR / delivered order           |
| Night contribution margin per delivered order | customer-cluster bootstrap ratio; linked refunds                   |                 -24.5733  |  -26.1334  |   -22.9794  |   0.001   | INR / delivered order           |

The -₹19.43 per-user fully allocated CM difference is an allocation view: fixed store-night cost is shared and does not increase because the treatment arm receives free delivery. For causal incremental treatment economics, lead with the -₹12.73 per-assigned-user variable-contribution effect; do not interpret the allocated difference as an extra store-cost effect.

### Randomization checks

| check                                |      control |   free_delivery |   difference_treatment_minus_control |    p_value | note                                                                |
|:-------------------------------------|-------------:|----------------:|-------------------------------------:|-----------:|:--------------------------------------------------------------------|
| Assignment ratio                     | 20902        |    21098        |                           0.00233333 | 0.338879   | 50:50 split check                                                   |
| City distribution                    |   nan        |      nan        |                         nan          | 0.492489   | Pearson chi-square across customer profile city                     |
| Signup tenure in days                |   256.569    |      253.617    |                          -2.95163    | 0.00884705 | Standardized mean difference = -0.0256; small practical difference  |
| Pre-period delivered orders per user |     3.41412  |        3.40757  |                          -0.00654887 | 0.825681   | 8-week pre-assignment period                                        |
| Pre-period delivered conversion      |     0.857669 |        0.868187 |                           0.0105174  | 0.00172623 | Small absolute imbalance; adjust for baseline in sensitivity models |

A small pre-period conversion imbalance is statistically detectable, so baseline-adjusted HC3 regressions are retained as sensitivity checks. The assignment ratio and city distribution are balanced; standardized signup-tenure difference is small.

### Weekly novelty trend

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

The order-frequency effect declines over the eight weeks and is approximately zero by week 8. This is evidence against treating the initial lift as a durable habit change.

## Bonus - Daytime behavior and forecast

Daytime orders per assigned customer are included in the experiment output. The free-delivery arm's daytime frequency effect is small and statistically non-significant; the night experiment should not be credited with a causal daytime spillover.

The 4-week weekday-plus-linear-trend forecast is exploratory and should be interpreted with wide uncertainty. It does not establish that additional night demand would be profitable.

## Limitations

1. No separate items or promotions dimension is supplied; SKU-level contribution and granular promo mechanics cannot be validated.
2. Acquisition cost, inventory shrinkage, customer-support cost and lifetime value are not supplied, so the reported measure is contribution margin under the provided cost sheet, not full company profit.
3. Break-even calculations assume observed variable contribution per order remains stable as density rises.
4. The forecast has only 56 daily launch observations and no holiday, weather, stockout or marketing variables.
