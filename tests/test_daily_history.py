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
from _evn_daily_tests.daily_history import daily_number, hourly_day_total, hourly_day_sum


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

    def test_sum_fallback_missing_boundary_or_hour(self):
        rows = self.sum_rows()
        for subset in (rows[1:], rows[:-1], rows[:10]+rows[11:]):
            with self.assertRaises(ValueError):
                hourly_day_sum(subset,0,86400)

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


if __name__ == "__main__":
    unittest.main()
