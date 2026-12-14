"""Pure recovery tests (no HA installation required)."""
import importlib.util
import sys
import types
import unittest
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "custom_components/energy_invoice_mk"
pkg = types.ModuleType("_evn_daily_tests")
pkg.__path__ = [str(root)]
sys.modules[pkg.__name__] = pkg
from _evn_daily_tests.daily_history import daily_number, hourly_day_total, hourly_day_sum, bounded_sum_delta


class DailyHistoryTests(unittest.TestCase):
    def rows(self, hours=24):
        return [{"end": (i+1)*3600, "state": (i+1)*0.5, "sum": 100-i}
                for i in range(hours)]

    def test_decreasing_sum_ignored(self):
        self.assertEqual(hourly_day_total(self.rows(),0,86400),12)

    def test_missing_hour(self):
        with self.assertRaises(ValueError):
            hourly_day_total(self.rows()[1:],0,86400)

    def test_midday_reset(self):
        rows = self.rows()
        rows[12]["state"] = 0
        with self.assertRaises(ValueError):
            hourly_day_total(rows,0,86400)

    def test_dst_day(self):
        self.assertEqual(hourly_day_total(self.rows(23),0,23*3600),11.5)
        self.assertEqual(hourly_day_total(self.rows(25),0,25*3600),12.5)

    def test_units(self):
        self.assertEqual(daily_number("1500","Wh"),1.5)
        self.assertEqual(daily_number("0.0015","MWh"),1.5)

    def test_zero_valid(self):
        rows = self.rows()
        for row in rows:
            row["state"] = 0
        self.assertEqual(hourly_day_total(rows,0,86400),0)


    def sum_rows(self, hours=24):
        return [{"end": i*3600, "sum": 100 + i*0.5, "state": 0 if i == hours else i*0.5}
                for i in range(hours+1)]

    def test_sum_fallback_midnight_reset(self):
        rows = self.sum_rows()
        with self.assertRaises(ValueError):
            hourly_day_total(rows,0,86400)
        self.assertEqual(hourly_day_sum(rows,0,86400),12)

    def test_sum_fallback_no_double_count(self):
        rows = self.sum_rows()
        rows[12]["state"] = 0
        self.assertEqual(hourly_day_sum(rows,0,86400),12)

    def test_sum_fallback_missing_boundary(self):
        rows = self.sum_rows()
        for subset in (rows[1:], rows[:-1]):
            with self.assertRaises(ValueError):
                hourly_day_sum(subset,0,86400)

    def test_sum_fallback_missing_intermediate_hour(self):
        rows = self.sum_rows()
        self.assertEqual(hourly_day_sum(rows[:10]+rows[11:],0,86400),12)
        self.assertEqual(hourly_day_sum([rows[0],rows[-1]],0,86400),12)

    def test_period_missing_internal_midnight(self):
        rows = self.sum_rows(72)
        rows = [row for i,row in enumerate(rows) if i not in (22,23,24,25,26,48)]
        self.assertEqual(bounded_sum_delta(rows,0,72*3600,day_key=lambda t:int(t//86400)),36)

    def test_period_observed_corrections_separate_days(self):
        rows = self.sum_rows(48)
        rows[12]["sum"] = rows[11]["sum"]-0.06
        rows[36]["sum"] = rows[35]["sum"]-0.06
        self.assertEqual(bounded_sum_delta(rows,0,48*3600,day_key=lambda t:int(t//86400)),24)

    def test_period_observed_large_reversal(self):
        rows = self.sum_rows(48)
        rows[30]["sum"] = rows[29]["sum"]-1
        with self.assertRaises(ValueError):
            bounded_sum_delta(rows,0,48*3600,day_key=lambda t:int(t//86400))

    def test_period_missing_outer_boundary_rejected(self):
        rows = self.sum_rows(48)
        with self.assertRaises(ValueError):
            bounded_sum_delta(rows[1:],0,48*3600)

    def test_sum_fallback_decreasing_sum(self):
        rows = self.sum_rows()
        rows[12]["sum"] = 90
        with self.assertRaises(ValueError):
            hourly_day_sum(rows,0,86400)

    def test_sum_fallback_dst(self):
        self.assertEqual(hourly_day_sum(self.sum_rows(23),0,23*3600),11.5)
        self.assertEqual(hourly_day_sum(self.sum_rows(25),0,25*3600),12.5)

    def test_sum_fallback_zero(self):
        rows = self.sum_rows()
        for row in rows:
            row["sum"] = 100
        self.assertEqual(hourly_day_sum(rows,0,86400),0)


    def test_real_november_30_signed_correction(self):
        states = [0,0,0,0,0,0,0,0,1.82,3.08,4.35,6.51,8.72,11.06,11.06,11.06,11.62,11.59,11.96,12.83,14.17,15.03,15.77,15.77,15.77]
        rows = [{"end": i*3600, "state": v, "sum": 20507.549776014697+v}
                for i,v in enumerate(states)]
        with self.assertRaises(ValueError):
            hourly_day_total(rows,0,86400)
        self.assertAlmostEqual(hourly_day_sum(rows,0,86400),15.77,places=8)

    def test_corrections_are_net_not_clamped(self):
        rows = self.sum_rows()
        rows[12]["sum"] = rows[11]["sum"] - 0.03
        self.assertAlmostEqual(hourly_day_sum(rows,0,86400),12)

    def test_multiple_corrections_over_budget_rejected(self):
        rows = self.sum_rows()
        rows[12]["sum"] = rows[11]["sum"] - 0.06
        rows[16]["sum"] = rows[15]["sum"] - 0.06
        with self.assertRaises(ValueError):
            hourly_day_sum(rows,0,86400)

    def test_negative_net_rejected(self):
        rows = [{"end":i*3600,"sum":100-i*0.001} for i in range(25)]
        with self.assertRaises(ValueError):
            hourly_day_sum(rows,0,86400)


if __name__ == "__main__":
    unittest.main()
