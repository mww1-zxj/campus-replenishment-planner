USE campus_supply_plan;
SET @run_id = 'campus-demo';
SET @plan_date = (SELECT MAX(plan_date) FROM daily_plan WHERE run_id = @run_id);

-- 当天缺货、限配与延期例外。只取早会要处理的行。
SELECT p.plan_date, p.sku, m.name, p.stock_open, p.open_order_units,
       p.abc_xyz, p.safety_stock, p.coverage_days, p.high_inventory, p.shortage_offset, p.regular_units, p.rush_units, p.alerts
FROM daily_plan AS p
JOIN sku_master AS m ON m.sku = p.sku
WHERE p.run_id = @run_id AND p.plan_date = @plan_date AND p.alerts <> '正常'
ORDER BY p.shortage_offset IS NULL, p.shortage_offset, p.priority DESC, p.sku;

-- 复盘商品服务水平和预测偏差。
SELECT * FROM sku_service_kpi WHERE run_id = @run_id
ORDER BY unit_fill_rate IS NULL, unit_fill_rate, sku;

-- 全店 KPI 按件数和金额重新聚合。
SELECT * FROM store_service_kpi WHERE run_id = @run_id;

-- 每个预算周期核对备用金与常规余额。
SELECT * FROM cycle_budget_audit WHERE run_id = @run_id ORDER BY cycle_no;

-- 对比承诺到货和仿真实际到货。
SELECT order_date, sku, quantity, original_eta, simulated_arrival,
       DATEDIFF(simulated_arrival, original_eta) AS days_late
FROM procurement_order
WHERE run_id = @run_id AND simulated_arrival > original_eta
ORDER BY days_late DESC, order_date, sku;
