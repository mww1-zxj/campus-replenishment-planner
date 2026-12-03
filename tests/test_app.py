import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


class WorkbenchTests(unittest.TestCase):
    def test_workbench_loads_and_accepts_scenario_and_reserve_changes(self):
        app_path = Path(__file__).resolve().parents[1] / "app.py"
        app = AppTest.from_file(str(app_path), default_timeout=25).run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.dataframe), 5)
        self.assertTrue(any(metric.label == "DOH（天）" for metric in app.metric))
        self.assertTrue(any(tab.label == "ABC-XYZ 分类" for tab in app.tabs))
        next(x for x in app.selectbox if x.label == "需求与供应情景").set_value("normal")
        next(x for x in app.slider if x.label == "其中加急备用金（元）").set_value(0)
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[3].value, "¥0.00")
