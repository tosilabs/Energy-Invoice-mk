from datetime import date
from pathlib import Path
import importlib.util
import unittest

def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parents[1] / "custom_components/energy_invoice_mk" / (name+".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

h = load("history_recovery")
b = load("billing")

class RecoveryTests(unittest.TestCase):
    def test_hour_end(self):
        rows = [{"start": 3600, "end": 7200, "state": 130, "sum": 40}]
        self.assertEqual(h.statistic_at_boundary(rows, 7200)["state"], 130)
        self.assertIsNone(h.statistic_at_boundary(rows, 10800))
    def test_milliseconds(self):
        self.assertEqual(h.timestamp(1764547200000), 1764547200)
    def test_reset_adjusted_sum(self):
        self.assertEqual(h.historical_delta({"sum": 100, "state": 1000}, {"sum": 160, "state": 10}), 60)
    def test_decrease(self):
        with self.assertRaises(ValueError):
            h.historical_delta({"sum": 100}, {"sum": 90})
    def test_overlap(self):
        self.assertTrue(h.overlaps({"period_start":"2026-11-01","period_end":"2026-11-30"},date(2026,11,20),date(2026,12,1)))
        self.assertFalse(h.overlaps({"period_start":"2026-11-01","period_end":"2026-11-30"},date(2026,12,1),date(2026,12,31)))
    def test_months(self):
        result = list(h.completed_periods(date(2026,10,1),date(2026,12,1),1,b.next_boundary))
        self.assertEqual(result, [(date(2026,10,1),date(2026,11,1)),(date(2026,11,1),date(2026,12,1))])

if __name__ == "__main__":
    unittest.main()
