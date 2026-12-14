"""Restore the known original Grid pair without inventing opening readings."""
from datetime import date, timedelta
from math import isfinite
import logging
from functools import partial
from uuid import uuid4

from .const import (
    CONF_PEAK_ENTITY, CONF_OFFPEAK_ENTITY, CONF_PERIOD_START_DATE,
    CONF_PERIOD_END_DATE, CONF_PERIOD_REVISION, CONF_OPENING_PEAK,
    CONF_OPENING_OFFPEAK, DOMAIN,
)

ORIGINAL_GRID = ("sensor.evn_monthly_billing_peak", "sensor.evn_monthly_billing_offpeak")
DAILY_GRID = ("sensor.grid_daily_peak", "sensor.grid_daily_offpeak")
_LOGGER = logging.getLogger(__name__)


def _number(value):
    try:
        result = float(value)
        return result if isfinite(result) and result >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def verified_snapshot(data, start, current):
    """Use only a valid bill of the original pair and the same period."""
    if not isinstance(data, dict) or data.get("billing_status") != "ok":
        return None
    if data.get("period_start") != start.isoformat():
        return None
    if data.get("daily_grid") is True:
        return None
    opening = []
    for index, (tariff, quantity) in enumerate((("peak", "vt"), ("offpeak", "nt"))):
        def field(key):
            return data.get(key, data.get("_" + key))
        if field(f"diag_{tariff}_entity") != ORIGINAL_GRID[index]:
            return None
        first = _number(field(f"diag_snapshot_{tariff}_kwh"))
        last = _number(field(f"diag_current_{tariff}_kwh"))
        used = _number(data.get(f"{quantity}_kwh", data.get(f"{quantity}_consumption")))
        if None in (first, last, used) or not first <= last <= current[index]:
            return None
        if abs(last - first - used) > 0.02:
            return None
        opening.append(first)
    return opening


def _note(coordinator, message):
    if getattr(coordinator, "_grid_migration_note", None) != message:
        coordinator._grid_migration_note = message
        _LOGGER.info("EVN Grid recovery: %s", message)


async def _recorded_snapshot(coordinator, start, current):
    """Recover the actual earlier opening from the original invoice's Recorder states."""
    from homeassistant.helpers import entity_registry as er
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.history import state_changes_during_period
    from homeassistant.util import dt as dt_util

    entity = er.async_get(coordinator.hass).async_get_entity_id(
        "sensor", DOMAIN, f"{coordinator.entry.entry_id}_total_cost")
    if not entity:
        return None
    # Raw history is normally retained for ten days. A bounded query also
    # avoids scanning an entire year when the original bill is unavailable.
    end = dt_util.utcnow()
    first = max(coordinator._midnight(start), end - timedelta(days=35))
    if first >= end:
        return None
    history = await get_instance(coordinator.hass).async_add_executor_job(
        partial(state_changes_during_period, coordinator.hass, first, end,
                entity, no_attributes=False, include_start_time_state=True))
    for state in reversed(history.get(entity, [])):
        opening = verified_snapshot(dict(state.attributes), start, current)
        if opening is not None:
            return opening
    return None


async def async_restore_original_grid(coordinator):
    """Repair the known daily-source or cumulative-mode regression."""
    if not coordinator._daily_mode() or tuple(coordinator._get_entity_ids()) not in (DAILY_GRID, ORIGINAL_GRID):
        return False
    await coordinator._load()
    active = coordinator._stored_data.get("active_period") or {}
    raw_start = active.get("start") or coordinator._get_cfg(CONF_PERIOD_START_DATE)
    if not raw_start:
        _note(coordinator, "Missing existing period start")
        return False
    try:
        start = date.fromisoformat(raw_start)
        end = active.get("end") or coordinator._get_cfg(CONF_PERIOD_END_DATE)
        current = []
        for entity in ORIGINAL_GRID:
            state = coordinator.hass.states.get(entity)
            if state is None or state.attributes.get("state_class") != "total_increasing" or state.attributes.get("meter_period") == "daily":
                _note(coordinator, f"Waiting for original cumulative sensor {entity}")
                return False
            value = _number(coordinator._get_sensor_value(entity))
            if value is None:
                _note(coordinator, f"Waiting for valid reading from {entity}")
                return False
            reset = state.attributes.get("last_reset")
            if reset:
                from homeassistant.util import dt as dt_util
                parsed = dt_util.parse_datetime(str(reset))
                if parsed is None or dt_util.as_local(parsed).date() >= start:
                    _note(coordinator, f"Original sensor reset during billing period: {entity}")
                    return False
            current.append(value)

        # The last valid invoice may have the exact opening already recovered
        # by Beta 3. Never derive it from a stale total alone.
        opening = None
        source = "existing cumulative period"
        if (active.get("start") == start.isoformat()
                and tuple(active.get("entities", ())) == ORIGINAL_GRID
                and not active.get("daily_grid", False)):
            candidate = [_number(v) for v in active.get("opening", [])]
            if len(candidate) == 2 and all(v is not None and v <= c for v,c in zip(candidate,current)):
                opening = candidate
        if opening is None:
            source = "saved verified invoice"
            opening = verified_snapshot(coordinator._stored_data.get("last_display"), start, current)
        if opening is None:
            source = "Recorder midnight boundary"
            stats = await coordinator._statistic_boundary(start, ORIGINAL_GRID)
            candidate = []
            for index, entity in enumerate(ORIGINAL_GRID):
                value = _number(await coordinator._get_raw_historical_value(entity, start))
                if value is None:
                    record = stats.get(entity)
                    value = _number(record.get("state")) if record else None
                if value is None or value > current[index]:
                    break
                candidate.append(value)
            if len(candidate) == 2:
                opening = candidate
        if opening is None:
            source = "earlier verified invoice in Recorder"
            try:
                opening = await _recorded_snapshot(coordinator, start, current)
            except Exception:
                _LOGGER.debug("Original bill history unavailable", exc_info=True)
        if opening is None:
            _note(coordinator, "Original sensors ready; no verified opening for " + raw_start)
            return False
    except (ValueError, TypeError, KeyError):
        _note(coordinator, "Invalid original meter or billing boundary")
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
        # Persist the verified opening so the next coordinator does not
        # have to query a potentially unavailable Recorder a second time.
        CONF_OPENING_PEAK: opening[0],
        CONF_OPENING_OFFPEAK: opening[1],
    }
    coordinator.hass.config_entries.async_update_entry(entry, options=options)
    _note(coordinator, f"Restored original cumulative Grid using {source}")
    return True
