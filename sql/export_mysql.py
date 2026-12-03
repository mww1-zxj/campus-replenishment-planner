"""Export the simulation to portable MySQL INSERT statements."""

import argparse
import csv
from pathlib import Path


def sql_value(value):
    if value is None or value == "":
        return "NULL"
    # MySQL knows the destination column types. Hex strings preserve UTF-8 and avoid
    # dependencies on the client character set or backslash quoting mode.
    return "CONVERT(X'" + str(value).encode("utf-8").hex() + "' USING utf8mb4)"


def insert(table, columns, rows, upsert_master=False):
    for start in range(0, len(rows), 200):
        values = ",\n".join(
            "(" + ", ".join(sql_value(v) for v in row) + ")" for row in rows[start:start + 200]
        )
        clause = ""
        if upsert_master:
            clause = " ON DUPLICATE KEY UPDATE sku = sku"
        quoted = ", ".join(f"`{col}`" for col in columns)
        yield f"INSERT INTO {table} ({quoted}) VALUES\n{values}{clause};\n"


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def export(data_dir, results_dir, destination, run_id):
    sources = (
        ("sku_master", data_dir / "products.csv",
         "sku name supplier unit_cents lead pack minimum opening_stock fixed_buffer priority "
         "rush_fee_cents surge_exposed delay_exposed",
         {}),
        ("daily_plan", results_dir / "daily_plan.csv",
         "plan_date sku stock_open received stock_close open_order_units safety_stock forecast_today "
         "actual_demand sold lost regular_units rush_units order_cost_yuan shortage_offset priority alerts "
         "unit_cents abc_xyz demand_cv coverage_days high_inventory",
         {"plan_date": "day", "actual_demand": "demand", "shortage_offset": "first_shortage_in_days"}),
        ("procurement_order", results_dir / "orders.csv",
         "order_date sku procurement_mode quantity cost_yuan original_eta simulated_arrival",
         {"order_date": "day", "procurement_mode": "mode"}),
        ("budget_ledger", results_dir / "budget_ledger.csv",
         "plan_date cycle_no regular_left_yuan reserve_left_yuan buy_yuan rush_yuan inventory_yuan",
         {"plan_date": "day", "cycle_no": "cycle"}),
    )
    statements = ["USE campus_supply_plan;\nSTART TRANSACTION;\n"]
    for table, path, fields, aliases in sources:
        columns = fields.split()
        rows = []
        nullable_upgrade = {"unit_cents", "abc_xyz", "demand_cv", "coverage_days", "high_inventory"}
        for row in read_csv(path):
            values = []
            for col in columns:
                name = aliases.get(col, col)
                value = row.get(name) if table == "daily_plan" and col in nullable_upgrade else row[name]
                if name == "high_inventory" and value not in ("", None):
                    value = {"true": 1, "false": 0, "1": 1, "0": 0}[str(value).lower()]
                values.append(value)
            rows.append(values)
        master = table == "sku_master"
        if not master:
            columns.insert(0, "run_id")
            rows = [[run_id, *row] for row in rows]
        statements.extend(insert(table, columns, rows, upsert_master=master))
    statements.append("COMMIT;\n")
    destination.write_text("".join(statements), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("demo"))
    parser.add_argument("--results", type=Path, default=Path("outputs"))
    parser.add_argument("--output", type=Path, default=Path("outputs/import.sql"))
    parser.add_argument("--run-id", default="campus-demo")
    args = parser.parse_args()
    if not 1 <= len(args.run_id) <= 64:
        parser.error("run-id 必须为 1 到 64 个字符。")
    export(args.data, args.results, args.output, args.run_id)
    print(args.output)


if __name__ == "__main__":
    main()
