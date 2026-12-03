import unittest
from dataclasses import replace
from datetime import timedelta
from io import BytesIO

from openpyxl import load_workbook

from planner.data import demo_data
from planner.segmentation import BUFFER_RULES, classify
from planner.simulation import POLICIES, Settings, inventory_risk, simulate
from planner.workbook import weekly_pack


class PlanningUpgradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.products, cls.records = demo_data()
        cls.settings = Settings()
        cls.strategies = [
            simulate(cls.products, cls.records, policy, "combined", cls.settings)
            for policy in POLICIES
        ]
        cls.result = cls.strategies[-1]

    def test_class_uses_warmup_and_handles_ties_boundaries_and_zero(self):
        seed = self.products[0]
        items = tuple(replace(seed, sku=sku, unit_cents=100) for sku in "ABCD")
        lookup = classify(items, {"A": [70, 70], "B": [16, 24], "C": [0, 20], "D": [0, 0]})
        self.assertEqual([s.code for s in lookup.values()], ["AX", "BX", "CZ", "CZ"])
        self.assertIsNone(lookup["D"].cv)
        changed = [replace(r, units=1000) if r.day >= self.result.days[0]["day"] else r
                   for r in self.records]
        after = simulate(self.products, changed, "adaptive", "combined")
        self.assertEqual(after.segments, self.result.segments)
        self.assertEqual(BUFFER_RULES["AY"], (2, 0.95))

    def test_bias_and_value_weighted_doh_reconcile(self):
        metrics = self.result.metrics()
        actuals = sum(row["demand"] for row in self.result.items)
        sales_cost = sum(row["sold"] * row["unit_cents"] / 100 for row in self.result.items)
        forecast = sum(row["forecast_today"] for row in self.result.items)
        weighted_inventory = sum(day["inventory_yuan"] for day in self.result.days)
        self.assertAlmostEqual(metrics["forecast_bias"], (forecast - actuals) / actuals)
        self.assertAlmostEqual(metrics["doh"], weighted_inventory / sales_cost)
        self.assertGreater(metrics["forecast_bias"], 0)
        no_demand = [replace(row, units=0) for row in self.records]
        zeros = simulate(self.products, no_demand, "adaptive", "normal").metrics()
        self.assertIsNone(zeros["doh"])
        self.assertIsNone(zeros["forecast_bias"])

    def test_high_inventory_edges_and_signal_agree_with_metrics(self):
        self.assertEqual(inventory_risk(14, 1.0, 14), (14.0, False))
        self.assertEqual(inventory_risk(15, 1.0, 14), (15.0, True))
        self.assertEqual(inventory_risk(1, 0.0, 14), (None, True))
        self.assertEqual(inventory_risk(0, 0.0, 14), (None, False))
        flagged = [row for row in self.result.items if row["high_inventory"]]
        self.assertTrue(flagged)
        self.assertTrue(all("高库存预警" in row["alerts"] for row in flagged))
        self.assertEqual(len(flagged), self.result.metrics()["high_inventory_sku_days"])

    def test_three_sheet_weekly_report_reconciles_orders_and_metrics(self):
        start = self.result.days[10]["day"]
        end = start + timedelta(days=6)
        workbook = load_workbook(BytesIO(weekly_pack(self.result, self.strategies, self.settings, start)))
        self.assertEqual(workbook.sheetnames, ["PO_建议单", "异常预警清单", "策略复盘KPI"])
        order_sheet = workbook["PO_建议单"]
        expected = [row for row in self.result.orders if start <= row["day"] <= end]
        all_rows = order_sheet[order_sheet.auto_filter.ref][1:]
        self.assertEqual(len(all_rows), len(expected))
        self.assertAlmostEqual(sum(r[8].value for r in all_rows),
                               sum(r["cost_yuan"] for r in expected))
        self.assertTrue(all(start <= row[1].value.date() <= end for row in all_rows))
        self.assertTrue(order_sheet.freeze_panes)
        review = workbook["策略复盘KPI"]
        self.assertAlmostEqual(review["E8"].value, self.result.metrics()["forecast_bias"])
        self.assertAlmostEqual(review["F8"].value, self.result.metrics()["doh"])
        self.assertGreater(len(workbook["异常预警清单"]["A"]), 5)
        with self.assertRaises(ValueError):
            weekly_pack(self.result, self.strategies, self.settings, start - timedelta(days=15))
