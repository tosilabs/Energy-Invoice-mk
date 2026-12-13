"""Helpers for conservative recovery from Home Assistant long-term statistics."""
from datetime import datetime, timedelta
from math import isfinite


def timestamp(value):
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    if isinstance(value, datetime):
        return value.timestamp()
    return value / 1000 if abs(value) > 1e11 else value


def statistic_at_boundary(rows, boundary):
    """Only accept the hourly bucket ending at the requested midnight."""
    for row in rows:
        try:
            if abs(timestamp(row["end"]) - boundary) > 1:
                continue
            result = {}
            for key in ("state", "sum"):
                v = row.get(key)
                result[key] = float(v) if v is not None and isfinite(float(v)) else None
            if result["state"] is not None and result["state"] >= 0:
                return result
        except (KeyError, ValueError, TypeError, OverflowError):
            continue
    return None


def historical_delta(first, last):
    """Use the reset-adjusted cumulative statistic, not raw meter readings."""
    a, b = first["sum"], last["sum"]
    if a is None or b is None or not all(isfinite(v) for v in (a, b)) or b < a:
        raise ValueError("Missing or decreasing cumulative statistic")
    return b - a


def overlaps(record, start, end):
    a, b = record.get("period_start"), record.get("period_end")
    return bool(a and b and a <= end.isoformat() and b >= start.isoformat())


def completed_periods(start, active_start, billing_day, next_boundary):
    """Enumerate completed cycles, including a possibly partial first period."""
    while start < active_start:
        boundary = min(next_boundary(start, billing_day), active_start)
        yield start, boundary
        start = boundary
