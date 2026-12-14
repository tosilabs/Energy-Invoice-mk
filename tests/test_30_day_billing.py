import importlib.util
from pathlib import Path
from datetime import date, timedelta
import unittest

spec = importlib.util.spec_from_file_location("billing", Path(__file__).resolve().parents[1] / "custom_components/energy_invoice_mk/billing.py")
billing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(billing)


class StandardCycleTests(unittest.TestCase):
    def test_30_days(self):
        start = date(2026,11,21)
        self.assertEqual(billing.scheduled_boundary(start), date(2026,12,21))
        self.assertEqual(billing.scheduled_boundary(start)-timedelta(days=1), date(2026,12,20))

    def test_leap_year(self):
        self.assertEqual(billing.scheduled_boundary(date(2028,2,1)), date(2028,3,2))

    def test_legacy_monthly(self):
        self.assertEqual(billing.scheduled_boundary(date(2026,11,21),1,False), date(2026,12,1))

    def test_budget_blocks(self):
        self.assertEqual(billing.control_metrics(100,200,10,30)["vt_limit"],630)
        self.assertEqual(billing.control_metrics(100,200,10,32)["vt_limit"],672)


if __name__ == "__main__":
    unittest.main()
