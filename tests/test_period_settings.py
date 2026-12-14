"""Regression tests for the editable automatic billing end."""
import sys
import types
import unittest
from pathlib import Path

pkg = types.ModuleType("_evn_period_tests")
pkg.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/energy_invoice_mk")]
sys.modules[pkg.__name__] = pkg
from _evn_period_tests.period_settings import suggested_end


class PeriodSettingsTests(unittest.TestCase):
    def test_standard_inclusive(self):
        self.assertEqual(suggested_end({"period_start_date":"2026-11-21"}),"2026-12-20")

    def test_year_boundary(self):
        self.assertEqual(suggested_end({"period_start_date":"2026-12-21"}),"2027-01-19")

    def test_leap_year(self):
        self.assertEqual(suggested_end({"period_start_date":"2028-02-01"}),"2028-03-01")

    def test_preserve_existing_manual_end(self):
        cfg = {"period_start_date":"2026-11-21","period_end_date":"2026-12-22"}
        self.assertEqual(suggested_end(cfg,cfg),"2026-12-22")

    def test_changed_start_recalculates(self):
        previous = {"period_start_date":"2026-11-21","period_end_date":"2026-12-22"}
        self.assertEqual(suggested_end({"period_start_date":"2026-12-23"},previous),"2027-01-21")

    def test_fixed_schedule(self):
        self.assertEqual(suggested_end({"period_start_date":"2026-11-21","standard_30_days":False,"billing_day":21}),"2026-12-20")

    def test_schedule_change_recalculates(self):
        old = {"period_start_date":"2026-11-21","period_end_date":"2026-12-22"}
        new = {"period_start_date":"2026-11-21","standard_30_days":False,"billing_day":25}
        self.assertEqual(suggested_end(new,old),"2026-11-24")

if __name__ == "__main__":
    unittest.main()
