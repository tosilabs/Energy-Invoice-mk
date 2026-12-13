import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("advanced", Path(__file__).resolve().parents[1] / "custom_components/energy_invoice_mk/advanced.py")
advanced = importlib.util.module_from_spec(spec)
spec.loader.exec_module(advanced)


class AdvancedTest(unittest.TestCase):
    def test_daily_total(self):
        self.assertEqual(advanced.daily_total(50, 12), 62)
        with self.assertRaises(ValueError):
            advanced.daily_total(50, -1)

    def test_allocation(self):
        bill = dict(vt_cost=50, nt_cost=40, td_cost=30, network_access_cost=10, municipal_tax_amount=5, total_cost=135)
        result = advanced.allocate((10,20),(10,20),(4,8),True,bill,0)
        self.assertEqual(result["home"]["total_kwh"],18)
        self.assertEqual(result["ev"]["total_kwh"],12)
        self.assertEqual(result["fixed_mkd"],15)
        self.assertEqual(result["rounding_mkd"],0)
        with self.assertRaises(ValueError):
            advanced.allocate((10,20),(10,20),(4,8),False,bill,0)


if __name__ == "__main__":
    unittest.main()
