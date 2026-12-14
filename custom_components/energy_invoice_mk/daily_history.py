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
    """Net daily energy from exact midnight sums; intermediate gaps are safe
    for the net difference, but prevent verification of unobserved corrections."""
    return bounded_sum_delta(rows, start, end)


def bounded_sum_delta(rows, start, end, *, day_key=None):
    """Read a reset-adjusted interval from exact opening/closing buckets.

    Intermediate samples are useful for detecting anomalous reversals, but
    are not needed for subtraction of cumulative endpoints. Never infer a
    missing endpoint, fill a missing hour with zero, or clamp signed changes.
    day_key assigns observed negative changes to local days.
    """
    expected = int(round((end-start)/3600))
    if expected <= 0 or abs((end-start)-expected*3600) > 1:
        raise ValueError("Unsupported hourly interval boundary")
    values = {}
    for row in rows:
        try:
            stop = timestamp(row["end"])
            index = int(round((stop-start)/3600))
            if not (0 <= index <= expected and abs(stop-start-index*3600) <= 1):
                continue
            value = daily_number(row["sum"])
        except (TypeError, KeyError, OverflowError):
            continue
        if index in values and abs(values[index]-value) > 0.000001:
            raise ValueError("Conflicting hourly sums")
        values[index] = value
    if 0 not in values or expected not in values:
        raise ValueError("Incomplete reset-adjusted hourly sums: missing interval boundary")
    ordered = sorted(values.items())
    corrections = {}
    for (_, a), (index, b) in zip(ordered, ordered[1:]):
        if b < a:
            key = day_key(start + index*3600 - 0.001) if day_key else None
            corrections.setdefault(key, []).append(a-b)
    if any(fsum(parts) > MAX_DAILY_SUM_CORRECTION_KWH + 0.000001
           for parts in corrections.values()):
        raise ValueError("Decreasing reset-adjusted hourly sum")
    net = values[expected] - values[0]
    if net < -0.000001:
        raise ValueError("Negative daily net consumption")
    return max(0.0, net)
