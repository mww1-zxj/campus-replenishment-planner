from __future__ import annotations

import argparse
import csv
from dataclasses import replace
from pathlib import Path

from planner.data import DEMO_DIR, read_data, write_demo
from planner.simulation import POLICIES, SCENARIOS, Settings, simulate


def write_csv(path: Path, rows: list[dict], columns: tuple[str, ...] = ()) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.2%}"


def write_report(path: Path, rows: list[dict], settings: Settings) -> None:
    lines = [
        "# 可复现仿真结果",
        "",
        f"每 {settings.cycle_days} 天采购预算 ¥{settings.budget_cents / 100:,.2f}，"
        f"其中 ¥{settings.reserve_cents / 100:,.2f} 专用于符合条件的加急，"
        f"固定覆盖策略设为 {settings.cover_days} 天。",
        "",
        "| 场景 | 安全库存策略 | 数量满足率 | 关键 SKU 满足率 | 未满足件数 | SKU 缺货天数 | 平均库存金额 | 采购总额 | 加急采购额 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        policy = POLICIES.get(row["policy"], "风险分层（全部预算可用于常规采购）")
        lines.append(
            f"| {SCENARIOS[row['scenario']]} | {policy} | {percent(row['fill_rate'])} | "
            f"{percent(row['critical_fill_rate'])} | {row['lost_units']} | {row['stockout_sku_days']} | "
            f"¥{row['avg_inventory_yuan']:,.2f} | ¥{row['buy_yuan']:,.2f} | ¥{row['rush_yuan']:,.2f} |"
        )
    lines += [
        "",
        "加急采购额包含商品采购款和固定加急费，已计入采购总额。平均库存金额按日末现货成本计算。",
        "关键 SKU 为优先级 ≥ 3 的商品。备用金对照在同一总预算内进行，取消预留后全额进入常规资金池。",
        "每组只对同一批需求与供应冲击比较。该报告展示单次可重复仿真，策略排序会随输入变化。",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="校园便利店供应计划回测与导出")
    subcommands = parser.add_subparsers(dest="command", required=True)
    demo = subcommands.add_parser("generate", help="重新生成内置的模拟数据")
    demo.add_argument("--output", type=Path, default=DEMO_DIR)
    backtest = subcommands.add_parser("backtest", help="逐情景运行三套策略")
    backtest.add_argument("--data", type=Path, default=DEMO_DIR)
    backtest.add_argument("--output", type=Path, default=Path("outputs"))
    backtest.add_argument("--budget", type=int, default=2000, help="周期采购预算（元）")
    backtest.add_argument("--reserve", type=int, default=100, help="加急备用金（元）")
    backtest.add_argument("--cover-days", type=int, default=5)
    args = parser.parse_args()
    if args.command == "generate":
        write_demo(args.output)
        return
    try:
        settings = Settings(args.budget * 100, args.reserve * 100, args.cover_days)
        products, records = read_data(args.data)
        results = [simulate(products, records, policy, scenario, settings)
                   for scenario in SCENARIOS for policy in POLICIES]
        no_reserve = simulate(products, records, "adaptive", "combined",
                              replace(settings, reserve_cents=0))
        no_reserve.policy = "adaptive_no_reserve"
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    args.output.mkdir(parents=True, exist_ok=True)
    metrics = [result.metrics() for result in (*results, no_reserve)]
    write_csv(args.output / "metrics.csv", metrics)
    write_report(args.output / "report.md", metrics, settings)
    selected = next(r for r in results if (r.policy, r.scenario) == ("adaptive", "combined"))
    write_csv(args.output / "daily_plan.csv", selected.items)
    write_csv(args.output / "budget_ledger.csv", selected.days)
    write_csv(args.output / "orders.csv", selected.orders,
              ("day", "sku", "mode", "quantity", "cost_yuan", "original_eta", "simulated_arrival"))
    print(f"已导出 {len(metrics)} 组比较、逐日计划、账本与采购单：{args.output.resolve()}")


if __name__ == "__main__":
    main()
