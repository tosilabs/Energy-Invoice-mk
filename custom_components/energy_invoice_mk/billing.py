"""Pure billing calendar and consumption control helpers."""
from calendar import monthrange
from datetime import date, timedelta
from math import isfinite


def next_boundary(start: date, billing_day: int) -> date:
    """First scheduled period start strictly after start; clamp short months."""
    if not 1 <= billing_day <= 31:
        raise ValueError("Billing day must be 1–31")
    year, month = start.year, start.month
    for _ in range(2):
        candidate = date(year, month, min(billing_day, monthrange(year, month)[1]))
        if candidate > start:
            return candidate
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    raise ValueError("Invalid period")


def scheduled_boundary(start: date, billing_day: int = 1, standard_30_days: bool = True) -> date:
    """Default to 30 calendar days; preserve fixed-day scheduling as an opt-out."""
    if standard_30_days:
        return start + timedelta(days=30)
    return next_boundary(start, billing_day)


def consumption(current: float, opening: float) -> float:
    """Reject missing, invalid or decreasing cumulative readings."""
    if not all(isfinite(v) and v >= 0 for v in (current, opening)):
        raise ValueError("Invalid meter reading")
    if current < opening:
        raise ValueError("Meter counter decreased; reconcile opening readings")
    return current - opening


def control_metrics(vt: float, nt: float, elapsed: float, period_days: int,
                    target_percent: float = 90, vt_share_target: float = 40,
                    target_block: int = 2) -> dict:
    """Forecast quantities and budget using the full planned billing period."""
    elapsed = min(float(period_days), max(elapsed, 1 / 24))
    remaining = max(0.0, period_days - elapsed)
    limit = (7 if target_block == 1 else 21) * period_days
    target = limit * target_percent / 100
    forecast_vt, forecast_nt = vt / elapsed * period_days, nt / elapsed * period_days
    share = 100 * vt / (vt + nt) if vt + nt else None
    return {
        "planned_days": period_days,
        "days_remaining": round(remaining, 2),
        "vt_limit": limit,
        "vt_target": round(target, 3),
        "vt_remaining": round(max(0, limit - vt), 3),
        "vt_daily_budget": round(max(0, target - vt) / remaining, 3) if remaining else 0.0,
        "vt_daily_max": round(max(0, limit - vt) / remaining, 3) if remaining else 0.0,
        "vt_forecast": round(forecast_vt, 3),
        "nt_forecast": round(forecast_nt, 3),
        "vt_share": round(share, 1) if share is not None else None,
        "nt_share": round(100 - share, 1) if share is not None else None,
        "vt_share_target": vt_share_target,
        "target_percent": target_percent,
        "target_block": target_block,
        "budget_status": ("exceeded" if vt > limit else "risk" if forecast_vt > limit
                          else "warning" if forecast_vt > target else "on_track"),
    }
