CREATE DATABASE IF NOT EXISTS campus_supply_plan CHARACTER SET utf8mb4;
USE campus_supply_plan;

CREATE TABLE IF NOT EXISTS sku_master (
    sku VARCHAR(40) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    supplier VARCHAR(100) NOT NULL,
    unit_cents INT UNSIGNED NOT NULL,
    `lead` INT UNSIGNED NOT NULL,
    pack INT UNSIGNED NOT NULL,
    minimum INT UNSIGNED NOT NULL,
    opening_stock INT UNSIGNED NOT NULL,
    fixed_buffer INT UNSIGNED NOT NULL,
    priority INT UNSIGNED NOT NULL,
    rush_fee_cents INT UNSIGNED NOT NULL,
    surge_exposed BOOLEAN NOT NULL,
    delay_exposed BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_plan (
    run_id VARCHAR(64) NOT NULL,
    plan_date DATE NOT NULL,
    sku VARCHAR(40) NOT NULL,
    stock_open INT UNSIGNED NOT NULL,
    received INT UNSIGNED NOT NULL,
    stock_close INT UNSIGNED NOT NULL,
    open_order_units INT UNSIGNED NOT NULL,
    safety_stock INT UNSIGNED NOT NULL,
    forecast_today DECIMAL(12,3) NOT NULL,
    actual_demand INT UNSIGNED NOT NULL,
    sold INT UNSIGNED NOT NULL,
    lost INT UNSIGNED NOT NULL,
    regular_units INT UNSIGNED NOT NULL,
    rush_units INT UNSIGNED NOT NULL,
    order_cost_yuan DECIMAL(12,2) NOT NULL,
    shortage_offset INT UNSIGNED NULL,
    priority INT UNSIGNED NOT NULL,
    alerts VARCHAR(120) NOT NULL,
    PRIMARY KEY (run_id, plan_date, sku),
    FOREIGN KEY (sku) REFERENCES sku_master(sku),
    CHECK (stock_close + sold = stock_open),
    CHECK (sold + lost = actual_demand)
);

CREATE TABLE IF NOT EXISTS procurement_order (
    run_id VARCHAR(64) NOT NULL,
    order_date DATE NOT NULL,
    sku VARCHAR(40) NOT NULL,
    procurement_mode VARCHAR(8) NOT NULL,
    quantity INT UNSIGNED NOT NULL,
    cost_yuan DECIMAL(12,2) NOT NULL,
    original_eta DATE NOT NULL,
    simulated_arrival DATE NOT NULL,
    PRIMARY KEY (run_id, order_date, sku, procurement_mode),
    FOREIGN KEY (run_id, order_date, sku) REFERENCES daily_plan(run_id, plan_date, sku)
);

CREATE TABLE IF NOT EXISTS budget_ledger (
    run_id VARCHAR(64) NOT NULL,
    plan_date DATE NOT NULL,
    cycle_no INT UNSIGNED NOT NULL,
    regular_left_yuan DECIMAL(12,2) NOT NULL,
    reserve_left_yuan DECIMAL(12,2) NOT NULL,
    buy_yuan DECIMAL(12,2) NOT NULL,
    rush_yuan DECIMAL(12,2) NOT NULL,
    inventory_yuan DECIMAL(12,2) NOT NULL,
    PRIMARY KEY (run_id, plan_date)
);

CREATE OR REPLACE VIEW sku_service_kpi AS
SELECT run_id, sku,
       SUM(actual_demand) AS demand_units,
       SUM(lost) AS unmet_units,
       SUM(sold) / NULLIF(SUM(actual_demand), 0) AS unit_fill_rate,
       SUM(lost > 0) AS stockout_days,
       SUM(ABS(forecast_today - actual_demand)) / NULLIF(SUM(actual_demand), 0) AS forecast_wape
FROM daily_plan
GROUP BY run_id, sku;

CREATE OR REPLACE VIEW cycle_budget_audit AS
SELECT run_id, cycle_no,
       SUM(buy_yuan - rush_yuan) AS regular_buy_yuan,
       SUM(rush_yuan) AS rush_buy_yuan,
       MIN(regular_left_yuan) AS closing_regular_yuan,
       MIN(reserve_left_yuan) AS closing_reserve_yuan,
       AVG(inventory_yuan) AS average_inventory_yuan
FROM budget_ledger
GROUP BY run_id, cycle_no;
