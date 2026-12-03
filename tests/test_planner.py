import itertools
import math
import unittest
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from planner.allocation import Option, allocate
from planner.data import HISTORY_DAYS, demo_data, read_data, validate, write_demo
from planner.forecast import METHODS, choose_model, predict_at, profile
from planner.simulation import (
    ItemPlan, POLICIES, SCENARIOS, Settings, make_options, simulate,
)


class ForecastTests(unittest.TestCase):
    def test_same_weekday_forecast_uses_only_past_comparable_days(self):
        values = [float(i % 7) for i in range(42)]
        expected = tuple(float(i % 7) * 1.5 for i in range(10))
        self.assertEqual(choose_model(values), METHODS[1])
        self.assertEqual(profile(values, [1.5] * 10, METHODS[1]), expected)
        self.assertEqual(predict_at(values + [500.0] * 10, 42, 43, METHODS[1]), 1)

    def test_csv_round_trip_and_duplicate_validation(self):
        products, records = demo_data()
        with TemporaryDirectory() as temp:
            write_demo(Path(temp))
            self.assertEqual(read_data(Path(temp)), (products, records))
        with self.assertRaises(ValueError):
            validate(products, [*records, records[0]])


class PlanningTests(unittest.TestCase):
    def test_optimizer_matches_brute_force_and_uses_cheaper_tie(self):
        groups = {
            "a": [Option(), Option(2, 275, 6), Option(4, 400, 8)],
            "b": [Option(), Option(3, 200, 5), Option(6, 550, 9)],
            "c": [Option(), Option(5, 310, 7)],
        }
        for budget in range(0, 1250, 25):
            chosen = allocate(groups, budget).values()
            actual = (sum(x.score for x in chosen), -sum(x.cents for x in chosen))
            expected = max((sum(x.score for x in opts), -sum(x.cents for x in opts))
                           for opts in itertools.product(*groups.values())
                           if sum(x.cents for x in opts) <= budget)
            self.assertEqual(actual, expected)

    def test_rush_can_only_prevent_shortage_after_its_own_eta(self):
        product = demo_data()[0][0]
        plan = ItemPlan(product, 0, {3: 80}, (15.0,) * 7, METHODS[0], 30)
        rush = make_options(plan, "rush")[-1]
        self.assertGreater(rush.quantity, 0)
        after = plan.project(rush.quantity, 1)
        self.assertEqual(after.lost[0], 15.0)
        self.assertEqual(sum(after.lost[1:3]), 0)
        self.assertEqual(rush.cents, rush.quantity * product.unit_cents + product.rush_fee_cents)

    def test_all_scenarios_preserve_budget_and_inventory_balances(self):
        products, records = demo_data()
        by_sku = {p.sku: p for p in products}
        settings = Settings()
        for scenario in SCENARIOS:
            for policy in POLICIES:
                with self.subTest(scenario=scenario, policy=policy):
                    result = simulate(products, records, policy, scenario, settings)
                    previous = {p.sku: p.opening_stock for p in products}
                    for row in result.items:
                        sku = row["sku"]
                        self.assertEqual(row["stock_open"], previous[sku] + row["received"])
                        self.assertEqual(row["stock_close"], row["stock_open"] - row["sold"])
                        self.assertEqual(row["demand"], row["lost"] + row["sold"])
                        self.assertGreaterEqual(row["stock_close"], 0)
                        previous[sku] = row["stock_close"]
                    for order in result.orders:
                        product = by_sku[order["sku"]]
                        qty = order["quantity"]
                        rush = order["mode"] == "加急"
                        self.assertEqual(qty % product.pack, 0)
                        self.assertGreaterEqual(qty, product.pack if rush else product.minimum)
                        self.assertEqual(order["original_eta"] - order["day"],
                                         timedelta(days=1 if rush else product.lead))
                        self.assertGreaterEqual(order["simulated_arrival"], order["original_eta"])
                    for index, day in enumerate(result.days):
                        self.assertGreaterEqual(day["regular_left_yuan"], 0)
                        self.assertGreaterEqual(day["reserve_left_yuan"], 0)
                        if (index + 1) % settings.cycle_days == 0:
                            cycle = result.days[index + 1 - settings.cycle_days:index + 1]
                            self.assertLessEqual(round(sum(x["buy_yuan"] for x in cycle), 2), 2000)
                            self.assertLessEqual(round(sum(x["rush_yuan"] for x in cycle), 2), 100)
                    self.assertEqual(len(result.days), len({r.day for r in records}) - HISTORY_DAYS)

    def test_orders_do_not_depend_on_not_yet_observed_demand(self):
        products, records = demo_data()
        day = sorted({record.day for record in records})[HISTORY_DAYS]
        changed = [replace(record, units=10 * record.units) if record.day >= day else record
                   for record in records]
        original = simulate(products, records, "adaptive", "combined")
        counterfactual = simulate(products, changed, "adaptive", "combined")
        first_orders = lambda result: [r for r in result.orders if r["day"] == day]
        self.assertEqual(first_orders(original), first_orders(counterfactual))
        self.assertTrue(first_orders(original))

    def test_budget_zero_and_invalid_reserve(self):
        products, records = demo_data()
        result = simulate(products, records, "cover", "normal", Settings(budget_cents=0, reserve_cents=0))
        self.assertFalse(result.orders)
        self.assertTrue(math.isfinite(result.metrics()["fill_rate"]))
        with self.assertRaises(ValueError):
            Settings(budget_cents=1, reserve_cents=2)


if __name__ == "__main__":
    unittest.main()
