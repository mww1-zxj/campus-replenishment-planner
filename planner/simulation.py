from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean

from planner.allocation import Option, allocate
from planner.data import HISTORY_DAYS, DailyDemand, Product, validate
from planner.forecast import choose_model, normalize, positive_error_buffer, profile
from planner.segmentation import BUFFER_RULES, CRITICAL_BUFFER_FLOOR, Segment, classify

COVERAGE_WINDOW_DAYS = 7

POLICIES = {
    "fixed": "固定安全库存",
    "cover": "固定覆盖天数",
    "adaptive": "风险分层缓冲",
}
SCENARIOS = {
    "normal": "常态（含已知考试周）",
    "surge": "未预告需求激增",
    "delay": "供应商延迟",
    "combined": "需求激增 + 延迟",
}


@dataclass(frozen=True)
class Settings:
    budget_cents: int = 200_000
    reserve_cents: int = 10_000
    cover_days: int = 5
    review_days: int = 5
    cycle_days: int = 28
    delay_days: int = 2
    overflow_days: int = 14

    def __post_init__(self) -> None:
        if not (
            0 <= self.reserve_cents <= self.budget_cents
            and 1 <= self.cover_days <= 14
            and 1 <= self.review_days <= 14
            and self.cycle_days >= 1
            and 0 <= self.delay_days <= 14
            and self.overflow_days >= 1
        ):
            raise ValueError("预算、备用金或天数参数无效。")


@dataclass
class Shipment:
    units: int
    expected: int
    actual: int


@dataclass(frozen=True)
class Projection:
    lost: tuple[float, ...]
    end: float


@dataclass
class ItemPlan:
    product: Product
    stock: int
    receipts: dict[int, int]
    demand: tuple[float, ...]
    model: str
    safety: int

    def project(self, quantity: int = 0, arrival: int = 0) -> Projection:
        remaining = float(self.stock)
        lost = []
        for offset, demand in enumerate(self.demand):
            remaining += self.receipts.get(offset, 0)
            if offset == arrival:
                remaining += quantity
            lost.append(max(0.0, demand - remaining))
            remaining = max(0.0, remaining - demand)
        return Projection(tuple(lost), remaining)


@dataclass
class Result:
    policy: str
    scenario: str
    items: list[dict]
    days: list[dict]
    orders: list[dict]
    segments: dict[str, Segment]

    def metrics(self) -> dict:
        actual = sum(row["demand"] for row in self.items)
        unmet = sum(row["lost"] for row in self.items)
        critical = [row for row in self.items if row["priority"] >= 3]
        critical_demand = sum(row["demand"] for row in critical)
        signed_error = sum(row["forecast_today"] - row["demand"] for row in self.items)
        inventory_cost = sum(row["stock_close"] * row["unit_cents"] for row in self.items)
        sold_cost = sum(row["sold"] * row["unit_cents"] for row in self.items)
        return {
            "policy": self.policy,
            "scenario": self.scenario,
            "fill_rate": 1 - unmet / actual if actual else None,
            "critical_fill_rate": (
                1 - sum(row["lost"] for row in critical) / critical_demand if critical_demand else None
            ),
            "forecast_wape": (
                sum(abs(row["forecast_today"] - row["demand"]) for row in self.items) / actual
                if actual else None
            ),
            "forecast_bias": signed_error / actual if actual else None,
            "doh": inventory_cost / sold_cost if sold_cost else None,
            "high_inventory_sku_days": sum(row["high_inventory"] for row in self.items),
            "lost_units": unmet,
            "stockout_sku_days": sum(row["lost"] > 0 for row in self.items),
            "avg_inventory_yuan": mean(row["inventory_yuan"] for row in self.days),
            "buy_yuan": sum(row["buy_yuan"] for row in self.days),
            "rush_yuan": sum(row["rush_yuan"] for row in self.days),
            "rush_orders": sum(row["mode"] == "加急" for row in self.orders),
            "budget_limited_sku_days": sum(row["budget_limited"] for row in self.items),
        }


def demand_with_scenario(record: DailyDemand, product: Product, index: int, scenario: str) -> int:
    surprise = scenario in {"surge", "combined"} and index % 37 in range(13, 18)
    return round(record.units * 1.7) if surprise and product.surge_exposed else record.units


def regular_delay(product: Product, index: int, scenario: str, settings: Settings) -> int:
    disrupted = scenario in {"delay", "combined"} and index % 19 in range(4, 12)
    return settings.delay_days if product.delay_exposed and disrupted else 0


def inventory_risk(on_hand: int, average: float, limit: int) -> tuple[float | None, bool]:
    coverage = on_hand / average if average else None
    excess = on_hand > 0 and (coverage is None or coverage > limit)
    return coverage, excess


def cover_buffer(demand: tuple[float, ...], lead: int, days: int) -> float:
    return sum(demand[lead:lead + days])


def safety_stock(policy: str, product: Product, history: list[float],
                 demand: tuple[float, ...], model: str, settings: Settings, segment: Segment,
                 lead_factor: float = 1.0) -> int:
    if policy == "fixed":
        return product.fixed_buffer
    if policy == "cover":
        return math.ceil(cover_buffer(demand, product.lead, settings.cover_days))
    floor_days, quantile = segment.effective_buffer_rule(product.priority)
    floor = cover_buffer(demand, product.lead, floor_days)
    uncertainty = positive_error_buffer(history, product.lead, model, quantile) * lead_factor
    return math.ceil(max(floor, uncertainty))


def make_options(plan: ItemPlan, mode: str) -> list[Option]:
    p = plan.product
    baseline = plan.project()
    if mode == "rush":
        arrival, end = 1, p.lead
        need = sum(baseline.lost[arrival:end])
        first = p.pack
    else:
        arrival, end = p.lead, len(plan.demand)
        if not any(baseline.lost) and plan.stock + sum(
            qty for day, qty in plan.receipts.items() if day <= p.lead
        ) > sum(plan.demand[:p.lead]) + plan.safety:
            return [Option()]
        need = sum(baseline.lost[arrival:]) + max(0.0, plan.safety - baseline.end)
        first = math.ceil(p.minimum / p.pack) * p.pack
    if need <= 1e-8:
        return [Option()]
    last = max(first, math.ceil(need / p.pack) * p.pack)
    options = [Option()]
    for qty in range(first, last + 1, p.pack):
        alternative = plan.project(qty, arrival)
        protected = sum(
            (baseline.lost[i] - alternative.lost[i]) * (len(plan.demand) - i)
            for i in range(arrival, end)
        )
        buffer_gain = 0.0
        if mode == "regular":
            buffer_gain = min(plan.safety, alternative.end) - min(plan.safety, baseline.end)
        score = round(100 * (protected * p.priority + 0.35 * buffer_gain))
        if score > options[-1].score:
            fee = p.rush_fee_cents if mode == "rush" else 0
            options.append(Option(qty, qty * p.unit_cents + fee, score))
    return options


def record_order(
    orders: list[dict], pipelines: dict[str, list[Shipment]], product: Product, option: Option,
    mode: str, index: int, dates: list[date], scenario: str, settings: Settings,
) -> None:
    if not option.quantity:
        return
    rush = mode == "rush"
    eta = index + (1 if rush else product.lead)
    arrival = eta + (0 if rush else regular_delay(product, index, scenario, settings))
    pipelines[product.sku].append(Shipment(option.quantity, eta, arrival))
    orders.append({
        "day": dates[index], "sku": product.sku, "mode": "加急" if rush else "常规",
        "quantity": option.quantity, "cost_yuan": option.cents / 100,
        "original_eta": dates[index] + timedelta(days=eta - index),
        "simulated_arrival": dates[index] + timedelta(days=arrival - index),
    })


def simulate(products: tuple[Product, ...], records: list[DailyDemand], policy: str,
             scenario: str, settings: Settings = Settings()) -> Result:
    if policy not in POLICIES or scenario not in SCENARIOS:
        raise ValueError("无法识别策略或情景。")
    dates = validate(products, records)
    by_key = {(r.day, r.sku): r for r in records}
    actual = {
        p.sku: [demand_with_scenario(by_key[d, p.sku], p, i, scenario)
                if i >= HISTORY_DAYS else by_key[d, p.sku].units for i, d in enumerate(dates)]
        for p in products
    }
    factors = {p.sku: [by_key[d, p.sku].known_factor for d in dates] for p in products}
    stock = {p.sku: p.opening_stock for p in products}
    pipelines: dict[str, list[Shipment]] = {p.sku: [] for p in products}
    initial_regular = settings.budget_cents - settings.reserve_cents
    regular_left, rush_left = 0, 0
    segments = classify(products, {sku: history[:HISTORY_DAYS] for sku, history in actual.items()})
    max_buffer_days = max(CRITICAL_BUFFER_FLOOR[0], *(days for days, _ in BUFFER_RULES.values()))
    result = Result(policy, scenario, [], [], [], segments)

    for i, day in enumerate(dates[HISTORY_DAYS:], HISTORY_DAYS):
        elapsed = i - HISTORY_DAYS
        cycle = elapsed // settings.cycle_days + 1
        if elapsed % settings.cycle_days == 0:
            regular_left, rush_left = initial_regular, settings.reserve_cents
        plans = {}
        weekly_average = {}
        received = {}
        delayed = set()
        for p in products:
            sku = p.sku
            received[sku] = sum(order.units for order in pipelines[sku] if order.actual == i)
            stock[sku] += received[sku]
            pipelines[sku] = [order for order in pipelines[sku] if order.actual > i]
            receipts: dict[int, int] = defaultdict(int)
            for order in pipelines[sku]:
                if order.expected == i:
                    order.expected = order.actual
                    delayed.add(sku)
                receipts[order.expected - i] += order.units
            history = normalize(actual[sku][:i], factors[sku][:i])
            model = choose_model(history)
            horizon = max(
                COVERAGE_WINDOW_DAYS,
                p.lead + max(settings.cover_days, settings.review_days, max_buffer_days),
            )
            calendar = factors[sku][i:i + horizon]
            future_factors = calendar + [1.0] * (horizon - len(calendar))
            demand = profile(history, future_factors, model)
            lead_factor = mean(future_factors[:p.lead])
            safety = safety_stock(policy, p, history, demand, model, settings, segments[sku], lead_factor)
            weekly_average[sku] = mean(demand[:COVERAGE_WINDOW_DAYS])
            plans[sku] = ItemPlan(p, stock[sku], dict(receipts), demand[:p.lead + settings.review_days], model, safety)

        before = {sku: plan.project() for sku, plan in plans.items()}
        open_units = {sku: sum(plan.receipts.values()) for sku, plan in plans.items()}
        rush_groups = {sku: make_options(plan, "rush") for sku, plan in plans.items()}
        rushed = allocate(rush_groups, rush_left)
        for sku, opt in rushed.items():
            if opt.quantity:
                receipts = plans[sku].receipts
                receipts[1] = receipts.get(1, 0) + opt.quantity
            record_order(result.orders, pipelines, plans[sku].product, opt, "rush",
                         i, dates, scenario, settings)
        after_rush = {sku: plan.project() for sku, plan in plans.items()}
        regular_groups = {sku: make_options(plan, "regular") for sku, plan in plans.items()}
        regular = allocate(regular_groups, regular_left)
        regular_cost = sum(opt.cents for opt in regular.values())
        rush_cost = sum(opt.cents for opt in rushed.values())
        regular_left -= regular_cost
        rush_left -= rush_cost

        for p in products:
            sku = p.sku
            plan = plans[sku]
            rush, order = rushed[sku], regular[sku]
            record_order(result.orders, pipelines, p, order, "regular", i, dates, scenario, settings)
            shortage_offset = next((d for d, units in enumerate(before[sku].lost)
                                    if units > 1e-8), None)
            budget_limited = (rush.quantity < rush_groups[sku][-1].quantity or
                              order.quantity < regular_groups[sku][-1].quantity)
            demand = actual[sku][i]
            projected = plan.project(order.quantity, p.lead)
            saved = max(0.0, sum(before[sku].lost) - sum(projected.lost))
            saved_early = max(0.0, sum(before[sku].lost[:p.lead]) - sum(after_rush[sku].lost[:p.lead]))
            sold = min(plan.stock, demand)
            stock[sku] = plan.stock - sold
            coverage, excess = inventory_risk(plan.stock, weekly_average[sku], settings.overflow_days)
            signals = []
            if shortage_offset == 0:
                signals.append("今日预计缺货")
            elif shortage_offset is not None:
                signals.append("预测缺货")
            if sku in delayed:
                signals.append("到货改期")
            if budget_limited:
                signals.append("预算限配")
            if excess:
                signals.append("高库存预警")
            if rush.quantity:
                signals.append("启用备用金")
            if not signals and order.quantity:
                signals.append("触发补货")
            result.items.append({
                "day": day, "sku": sku, "name": p.name, "priority": p.priority,
                "supplier": p.supplier, "unit_cents": p.unit_cents, "pack": p.pack,
                "abc_xyz": segments[sku].code, "demand_cv": segments[sku].cv,
                "stock_open": plan.stock, "stock_close": stock[sku],
                "received": received[sku], "open_order_units": open_units[sku],
                "lead_days": p.lead, "coverage_days": round(coverage, 2) if coverage is not None else None,
                "high_inventory": excess,
                "safety_stock": plan.safety,
                "reorder_point": math.ceil(sum(plan.demand[:p.lead]) + plan.safety),
                "forecast_today": round(plan.demand[0], 3), "forecast_model": plan.model,
                "first_shortage_in_days": shortage_offset,
                "lost_before_regular": round(sum(before[sku].lost[:p.lead]), 2),
                "regular_units": order.quantity, "rush_units": rush.quantity,
                "order_cost_yuan": (order.cents + rush.cents) / 100,
                "projected_avoided_loss": round(saved, 2),
                "rush_avoided_early_loss": round(saved_early, 2),
                "budget_limited": budget_limited, "alerts": " / ".join(signals) or "正常",
                "demand": demand, "sold": sold, "lost": demand - sold,
            })
        result.days.append({
            "day": day, "cycle": cycle, "regular_left_yuan": regular_left / 100,
            "reserve_left_yuan": rush_left / 100,
            "buy_yuan": (regular_cost + rush_cost) / 100, "rush_yuan": rush_cost / 100,
            "inventory_yuan": sum(stock[p.sku] * p.unit_cents for p in products) / 100,
        })
    return result
