"""Conservative recovery of the original cumulative Grid source."""
from datetime import date
from uuid import uuid4

from .const import (
    CONF_PEAK_ENTITY, CONF_OFFPEAK_ENTITY, CONF_PERIOD_START_DATE,
    CONF_PERIOD_END_DATE, CONF_PERIOD_REVISION, CONF_OPENING_PEAK,
    CONF_OPENING_OFFPEAK,
)

ORIGINAL_GRID = ("sensor.evn_monthly_billing_peak", "sensor.evn_monthly_billing_offpeak")
DAILY_GRID = ("sensor.grid_daily_peak", "sensor.grid_daily_offpeak")


async def async_restore_original_grid(coordinator):
    """Only migrate the known regression; never guess or replace custom meters."""
    if not coordinator._daily_mode() or tuple(coordinator._get_entity_ids()) != DAILY_GRID:
        return False
    await coordinator._load()
    active = coordinator._stored_data.get("active_period") or {}
    raw_start = active.get("start") or coordinator._get_cfg(CONF_PERIOD_START_DATE)
    if not raw_start:
        return False
    try:
        start = date.fromisoformat(raw_start)
        end = active.get("end") or coordinator._get_cfg(CONF_PERIOD_END_DATE)
        # A complete, monotonic pair at the existing billing boundary is required.
        stats = await coordinator._statistic_boundary(start, ORIGINAL_GRID)
        for entity in ORIGINAL_GRID:
            state = coordinator.hass.states.get(entity)
            if state is None or state.attributes.get("meter_period") == "daily":
                return False
            current = coordinator._get_sensor_value(entity)
            opening = await coordinator._get_raw_historical_value(entity, start)
            if opening is None:
                record = stats.get(entity)
                opening = record.get("state") if record else None
            if current is None or opening is None or current < opening or opening < 0:
                return False
    except (ValueError, TypeError, KeyError):
        return False
    entry = coordinator.entry
    options = {
        **entry.options,
        CONF_PEAK_ENTITY: ORIGINAL_GRID[0],
        CONF_OFFPEAK_ENTITY: ORIGINAL_GRID[1],
        "daily_grid": False,
        CONF_PERIOD_START_DATE: start.isoformat(),
        CONF_PERIOD_END_DATE: end,
        CONF_PERIOD_REVISION: uuid4().hex,
        CONF_OPENING_PEAK: None,
        CONF_OPENING_OFFPEAK: None,
    }
    coordinator.hass.config_entries.async_update_entry(entry, options=options)
    return True
