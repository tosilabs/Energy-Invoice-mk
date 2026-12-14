"""Pure configuration helpers for the inclusive billing date picker."""
from datetime import date, timedelta
from .billing import scheduled_boundary


def suggested_end(values, previous=None):
    """Preserve an existing manual end unless the start or schedule changes."""
    start = date.fromisoformat(values["period_start_date"])
    standard = values.get("standard_30_days", True)
    day = int(values.get("billing_day", 1))
    if previous and previous.get("period_start_date") == start.isoformat():
        same_mode = standard == previous.get("standard_30_days", True)
        same_day = standard or day == int(previous.get("billing_day", 1))
        if same_mode and same_day and previous.get("period_end_date"):
            return previous["period_end_date"]
    return (scheduled_boundary(start, day, standard)-timedelta(days=1)).isoformat()
