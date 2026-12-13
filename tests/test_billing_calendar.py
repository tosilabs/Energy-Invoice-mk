"""Pure billing calendar tests (no Home Assistant runtime required)."""
from datetime import date
from pathlib import Path
import importlib.util
import unittest

spec = importlib.util.spec_from_file_location("billing", Path(__file__).parents[1] / "custom_components/energy_invoice_mk/billing.py")
billing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(billing)

class TestCalendar(unittest.TestCase):
    def test_year_boundary(self):
        self.assertEqual(billing.next_boundary(date(2026,12,1),1), date(2027,1,1))
    def test_short_month(self):
        self.assertEqual(billing.next_boundary(date(2026,1,31),31), date(2026,2,28))
    def test_leap_month(self):
        self.assertEqual(billing.next_boundary(date(2028,1,31),31), date(2028,2,29))
    def test_short_month_recovers(self):
        self.assertEqual(billing.next_boundary(date(2026,2,28),31), date(2026,3,31))
    def test_custom_day(self):
        self.assertEqual(billing.next_boundary(date(2026,12,10),15), date(2026,12,15))
    def test_reset_rejected(self):
        with self.assertRaises(ValueError):
            billing.consumption(5,100)
    def test_invalid_reading(self):
        with self.assertRaises(ValueError):
            billing.consumption(float("nan"),0)
    def test_control(self):
        result = billing.control_metrics(300,450,15,30)
        self.assertEqual(result["vt_remaining"],330)
        self.assertEqual(result["vt_forecast"],600)
        self.assertEqual(result["vt_share"],40)
        self.assertEqual(result["vt_daily_budget"],17.8)
    def test_exceeded(self):
        self.assertEqual(billing.control_metrics(700,0,20,30)["budget_status"],"exceeded")
    def test_no_consumption(self):
        self.assertIsNone(billing.control_metrics(0,0,1,31)["vt_share"])

if __name__ == "__main__":
    unittest.main()
