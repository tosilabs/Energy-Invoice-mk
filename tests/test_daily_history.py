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
from _evn_daily_tests.daily_history import daily_number, hourly_day_total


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


if __name__ == "__main__":
    unittest.main()
