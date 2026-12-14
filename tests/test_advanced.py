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


    def test_exclusive_home_and_ev(self):
        bill = dict(vt_cost=50, nt_cost=40, td_cost=30, network_access_cost=10, municipal_tax_amount=5, total_cost=135)
        r = advanced.allocate((10,20),(6,12),(4,8),False,bill,0)
        self.assertEqual(r["home"]["vt_cost_mkd"],30)
        self.assertEqual(r["ev"]["distribution_mkd"],12)
        self.assertEqual(r["rounding_mkd"],0)

    def test_overlaps(self):
        a = dict(period_start="2026-11-01",period_end="2026-11-30",estimated=True)
        b = dict(period_start="2026-10-21",period_end="2026-11-20")
        valid, excluded = advanced.nonoverlapping_history([a,b],"2026-11-21")
        self.assertEqual(valid,[b])
        self.assertEqual(excluded,[a])


    def test_independent_meters_tolerate_five_kwh_per_tariff(self):
        bill = dict(vt_cost=50, nt_cost=40, td_cost=30, network_access_cost=10, municipal_tax_amount=5, total_cost=135)
        r = advanced.allocate((10,20),(8,13),(7,12),False,bill,0)
        self.assertEqual(r["home"]["total_kwh"],21)
        self.assertEqual(r["ev"]["total_kwh"],19)
        self.assertEqual(r["measurement_difference_kwh"],{"vt":-5,"nt":-5})
        self.assertTrue(r["allocation_scaled"])
        self.assertAlmostEqual(r["home"]["allocated_total_kwh"]+r["ev"]["allocated_total_kwh"],30)
        self.assertAlmostEqual(r["home"]["cost_mkd"]+r["ev"]["cost_mkd"],120,places=2)
        self.assertAlmostEqual(r["rounding_mkd"],0,places=2)

    def test_missing_usage_remains_unallocated(self):
        bill = dict(vt_cost=50, nt_cost=40, td_cost=30, network_access_cost=10, municipal_tax_amount=5, total_cost=135)
        r = advanced.allocate((10,20),(4,8),(4,8),False,bill,0)
        self.assertEqual(r["unallocated"]["total_kwh"],6)
        self.assertFalse(r["allocation_scaled"])

    def test_inclusive_small_difference(self):
        bill = dict(vt_cost=50, nt_cost=40, td_cost=30, network_access_cost=10, municipal_tax_amount=5, total_cost=135)
        r = advanced.allocate((10,20),(3,20),(5,10),True,bill,0)
        self.assertEqual(r["home"]["vt_kwh"],0)
        self.assertEqual(r["inclusive_shortfall_kwh"]["vt"],2)

    def test_forecast_uses_allocated_not_overmeasured_kwh(self):
        bill = dict(vt_cost=50, nt_cost=40, td_cost=30, network_access_cost=10, municipal_tax_amount=5, total_cost=135)
        details = {"status":"ok", **advanced.allocate((10,20),(8,13),(7,12),False,bill,0)}
        forecast = advanced.project_allocation((10,20),(30,60),details,
            dict(vt_cost=150,nt_cost=120,td_cost=90,network_access_cost=10,municipal_tax_amount=5,total_cost=375),0)
        self.assertEqual(forecast["status"],"ok")
        self.assertAlmostEqual(forecast["home"]["allocated_total_kwh"]+forecast["ev"]["allocated_total_kwh"],90)

    def test_large_discrepancy_still_detected(self):
        bill = dict(vt_cost=50, nt_cost=40, td_cost=30, network_access_cost=10, municipal_tax_amount=5, total_cost=135)
        with self.assertRaises(ValueError):
            advanced.allocate((10,20),(12,15),(4,8),False,bill,0)


if __name__ == "__main__":
    unittest.main()
