from datetime import date
from custom_components.energy_invoice_mk.calculator import preset_dates, valid_range


def test_30_day_preset_is_inclusive():
    today = date(2026, 12, 14)
    start, end = preset_dates(today)
    assert (end-start).days == 29
    assert valid_range(start, end, today)


def test_previous_month_across_year_and_leap_day():
    assert preset_dates(date(2026, 1, 5), True) == (date(2025, 12, 1), date(2025, 12, 31))
    assert preset_dates(date(2024, 3, 1), True) == (date(2024, 2, 1), date(2024, 2, 29))


def test_invalid_calculator_ranges():
    today = date(2026, 12, 14)
    assert not valid_range(date(2026, 1, 1), today, today)
    assert not valid_range(today, date(2026, 12, 15), today)
    assert not valid_range(today, date(2026, 12, 13), today)
