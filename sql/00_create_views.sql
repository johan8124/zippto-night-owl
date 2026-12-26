-- Run from the repository root in DuckDB.
-- The ZIP must first be unpacked by: python src/run_analysis.py --zip data/raw/zippto_night_owl_v1.zip

CREATE OR REPLACE VIEW raw_orders AS
SELECT * FROM read_csv_auto('data/raw/extracted/orders.csv', header = true, sample_size = -1);

CREATE OR REPLACE VIEW customers AS
SELECT * FROM read_csv_auto('data/raw/extracted/customers.csv', header = true, sample_size = -1);

CREATE OR REPLACE VIEW stores AS
SELECT * FROM read_csv_auto('data/raw/extracted/stores.csv', header = true, sample_size = -1);

CREATE OR REPLACE VIEW riders AS
SELECT * FROM read_csv_auto('data/raw/extracted/riders.csv', header = true, sample_size = -1);

CREATE OR REPLACE VIEW experiment_assignment AS
SELECT * FROM read_csv_auto('data/raw/extracted/experiment_assignment.csv', header = true, sample_size = -1);

CREATE OR REPLACE VIEW rider_hourly_cost AS
SELECT * FROM read_csv_auto('data/raw/extracted/cost_rider_by_hour.csv', header = true, sample_size = -1);

CREATE OR REPLACE VIEW clean_orders AS
SELECT * FROM read_csv_auto('data/processed/clean_orders.csv.gz', header = true, sample_size = -1);

CREATE OR REPLACE VIEW customer_experiment_metrics AS
SELECT * FROM read_csv_auto('data/processed/customer_level_experiment_metrics.csv', header = true, sample_size = -1);
