-- Bonus: Is randomized free delivery associated with more daytime orders?
SELECT experiment_group,
       COUNT(*) AS assigned_customers,
       AVG(day_delivered) AS daytime_orders_per_assigned_customer
FROM customer_experiment_metrics
GROUP BY experiment_group
ORDER BY experiment_group;

-- Descriptive only: night buyers vs non-night buyers. This comparison is not randomized.
SELECT night_buyer,
       COUNT(*) AS customers,
       AVG(day_delivered) AS mean_daytime_orders,
       MEDIAN(day_delivered) AS median_daytime_orders
FROM customer_experiment_metrics
GROUP BY night_buyer
ORDER BY night_buyer;
