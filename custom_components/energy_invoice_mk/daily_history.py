"""Daily Utility Meter recovery independent of Recorder cumulative sums."""
from math import isfinite, fsum

# Allow small signed meter corrections, not major statistic reversals.
MAX_DAILY_SUM_CORRECTION_KWH = 0.1
from .history_recovery import timestamp


def daily_number(value, unit="kWh"):
    factor = {"Wh": .001, "kWh": 1, "MWh": 1000}.get(unit)
    if factor is None:
        raise ValueError("Daily meter must report Wh, kWh or MWh")
    value = float(value) * factor
    if not isfinite(value) or value < 0:
        raise ValueError("Invalid daily meter reading")
    return value


def hourly_day_total(rows, start, end):
    """Require every finished hour; read raw states, never cumulative sum.

    A midnight-reset daily meter is nondecreasing within a local day.
    A missing bucket or an intra-day reset is not a zero consumption day.
    """
    expected = int(round((end-start)/3600))
    if expected <= 0 or abs((end-start)-expected*3600) > 1:
        raise ValueError("Unsupported hourly day boundary")
    values = {}
    for row in rows:
        try:
            stop = timestamp(row["end"])
            index = int(round((stop-start)/3600))
            if 1 <= index <= expected and abs(stop-start-index*3600) <= 1:
                values[index] = daily_number(row["state"])
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
    if len(values) != expected:
        raise ValueError("Incomplete daily hourly states")
    ordered = [values[i] for i in range(1,expected+1)]
    if any(b+0.000001 < a for a,b in zip(ordered, ordered[1:])):
        raise ValueError("Daily meter decreased within the day")
    return ordered[-1]

def hourly_day_sum(rows, start, end):
    """Estimate a finished day's consumption using Recorder's reset-aware sum.

    Both midnight boundaries and every intervening hourly sample must exist.
    Never guess missing readings. Keep small signed corrections in the net
    difference, and reject material reversals.
    """
    expected = int(round((end-start)/3600))
    if expected <= 0 or abs((end-start)-expected*3600) > 1:
        raise ValueError("Unsupported hourly day boundary")
    values = {}
    for row in rows:
        try:
            stop = timestamp(row["end"])
            index = int(round((stop-start)/3600))
            if 0 <= index <= expected and abs(stop-start-index*3600) <= 1:
                value = daily_number(row["sum"])
                if index in values and abs(values[index]-value) > 0.000001:
                    raise ValueError("Conflicting hourly sums")
                values[index] = value
        except (TypeError, KeyError, OverflowError):
            continue
    if len(values) != expected+1:
        raise ValueError("Incomplete reset-adjusted hourly sums")
    ordered = [values[i] for i in range(expected+1)]
    negative = fsum(max(0.0, a-b) for a,b in zip(ordered, ordered[1:]))
    if negative > MAX_DAILY_SUM_CORRECTION_KWH + 0.000001:
        raise ValueError("Decreasing reset-adjusted hourly sum")
    net = ordered[-1] - ordered[0]
    if net < -0.000001:
        raise ValueError("Negative daily net consumption")
    return max(0.0, net)
