"""DataUpdateCoordinator for Energy Invoice MK - EVN Macedonia billing."""
from __future__ import annotations

import asyncio
import logging
import math
from functools import partial
import os
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
import homeassistant.util.dt as dt_util

from .const import (
    CONF_CONSUMER_NAME,
    CONF_LAST_INVOICE_END,
    CONF_MUNICIPAL_TAX,
    CONF_NETWORK_ACCESS,
    CONF_NOTIFY_ON_PERIOD_END,
    CONF_NOTIFY_SERVICE,
    CONF_NT_RATE,
    CONF_NT_SENSOR,
    CONF_OFFPEAK_ENTITY,
    CONF_PEAK_ENTITY,
    CONF_PERIOD_START_DATE,
    CONF_SNAPSHOT_ENTITY_OFFPEAK,
    CONF_SNAPSHOT_ENTITY_PEAK,
    CONF_SNAPSHOT_OFFPEAK,
    CONF_SNAPSHOT_PEAK,
    CONF_TD_RATE,
    CONF_VAT_PERCENT,
    CONF_VT_BLOCK1_RATE,
    CONF_VT_BLOCK2_RATE,
    CONF_VT_BLOCK3_RATE,
    CONF_VT_BLOCK4_RATE,
    CONF_VT_SENSOR,
    DATA_DAILY_AVERAGE_COST,
    DATA_DAYS_IN_PERIOD,
    DATA_ENERGY_COST,
    DATA_ESTIMATED_MONTHLY,
    DATA_LAST_30_DAYS_CONSUMPTION,
    DATA_LAST_30_DAYS_COST,
    DATA_MUNICIPAL_TAX,
    DATA_NETWORK_ACCESS,
    DATA_NT_CONSUMPTION,
    DATA_NT_COST,
    DATA_PERIOD_END,
    DATA_PERIOD_HISTORY,
    DATA_PERIOD_START,
    DATA_PREVIOUS_MONTH_CONSUMPTION,
    DATA_PREVIOUS_MONTH_COST,
    DATA_PREVIOUS_PERIOD_CONSUMPTION,
    DATA_PREVIOUS_PERIOD_COST,
    DATA_SUBTOTAL,
    DATA_TD_COST,
    DATA_THIS_YEAR_CONSUMPTION,
    DATA_THIS_YEAR_COST,
    DATA_TOTAL_CONSUMPTION,
    DATA_TOTAL_COST,
    DATA_TOTAL_WITH_VAT,
    DATA_VAT_AMOUNT,
    DATA_VT_BLOCK1_COST,
    DATA_VT_BLOCK1_KWH,
    DATA_VT_BLOCK2_COST,
    DATA_VT_BLOCK2_KWH,
    DATA_VT_BLOCK3_COST,
    DATA_VT_BLOCK3_KWH,
    DATA_VT_BLOCK4_COST,
    DATA_VT_BLOCK4_KWH,
    DATA_VT_CONSUMPTION,
    DATA_VT_COST,
    DEFAULT_MUNICIPAL_TAX,
    DEFAULT_NETWORK_ACCESS,
    DEFAULT_NT_RATE,
    DEFAULT_TD_RATE,
    DEFAULT_VAT_PERCENT,
    DEFAULT_VT_BLOCK1_RATE,
    DEFAULT_VT_BLOCK2_RATE,
    DEFAULT_VT_BLOCK3_RATE,
    DEFAULT_VT_BLOCK4_RATE,
    DOMAIN,
    INVOICE_DIR,
    STORAGE_KEY,
    STORAGE_VERSION,
    VT_BLOCK1_LIMIT,
    VT_BLOCK2_LIMIT,
    VT_BLOCK3_LIMIT,
)

from .billing import next_boundary, scheduled_boundary, consumption, control_metrics
from .advanced import CONSUMER_KEYS, daily_total, allocate, nonoverlapping_history, project_allocation
from .history_recovery import statistic_at_boundary, historical_delta, overlaps, completed_periods
from .daily_history import daily_number, hourly_day_total, hourly_day_sum, bounded_sum_delta
from .const import (CONF_BILLING_DAY, DEFAULT_BILLING_DAY, CONF_PERIOD_END_DATE,
    CONF_AUTO_RESET, CONF_TARGET_PERCENT, CONF_VT_SHARE_TARGET, CONF_TARGET_BLOCK,
    CONF_PERIOD_REVISION, CONF_OPENING_PEAK, CONF_OPENING_OFFPEAK)

_LOGGER = logging.getLogger(__name__)

_D = Decimal  # shorthand


def _d(value: float | int | str) -> Decimal:
    return Decimal(str(value))


def _calculate_vt_cost(
    vt_kwh: Decimal,
    block1_rate: Decimal,
    block2_rate: Decimal,
    block3_rate: Decimal,
    block4_rate: Decimal,
    billing_days: int = 30,
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal, Decimal, Decimal, Decimal]:
    """Tiered block pricing for VT consumption. Returns (total, b1..b4 kWh, b1..b4 cost)."""
    remaining = vt_kwh

    b1_kwh = min(remaining, _d(7 * billing_days))
    remaining -= b1_kwh

    b2_kwh = min(remaining, _d(14 * billing_days))
    remaining -= b2_kwh

    b3_kwh = min(remaining, _d(14 * billing_days))
    remaining -= b3_kwh

    b4_kwh = remaining

    b1_cost = b1_kwh * block1_rate
    b2_cost = b2_kwh * block2_rate
    b3_cost = b3_kwh * block3_rate
    b4_cost = b4_kwh * block4_rate
    total = b1_cost + b2_cost + b3_cost + b4_cost

    return total, b1_kwh, b2_kwh, b3_kwh, b4_kwh, b1_cost, b2_cost, b3_cost, b4_cost


def calculate_evn_bill(
    vt_kwh: float,
    nt_kwh: float,
    vt_block1_rate: float = DEFAULT_VT_BLOCK1_RATE,
    vt_block2_rate: float = DEFAULT_VT_BLOCK2_RATE,
    vt_block3_rate: float = DEFAULT_VT_BLOCK3_RATE,
    vt_block4_rate: float = DEFAULT_VT_BLOCK4_RATE,
    nt_rate: float = DEFAULT_NT_RATE,
    td_rate: float = DEFAULT_TD_RATE,
    network_access: float = DEFAULT_NETWORK_ACCESS,
    vat_percent: float = DEFAULT_VAT_PERCENT,
    municipal_tax: float = DEFAULT_MUNICIPAL_TAX,
    billing_days: int = 30,
) -> dict[str, Any]:
    """Full EVN Macedonia bill calculation using Decimal arithmetic."""
    if billing_days < 1:
        raise ValueError('billing_days must be positive')
    vt = _d(consumption(vt_kwh, 0))
    nt = _d(consumption(nt_kwh, 0))
    total_kwh = vt + nt

    (
        vt_cost,
        b1_kwh, b2_kwh, b3_kwh, b4_kwh,
        b1_cost, b2_cost, b3_cost, b4_cost,
    ) = _calculate_vt_cost(vt, _d(vt_block1_rate), _d(vt_block2_rate), _d(vt_block3_rate), _d(vt_block4_rate), billing_days)

    nt_cost = nt * _d(nt_rate)
    energy_cost = vt_cost + nt_cost
    td_cost = total_kwh * _d(td_rate)
    net_access = _d(network_access)
    subtotal = energy_cost + td_cost + net_access
    vat_amount = subtotal * (_d(vat_percent) / _d(100))
    total_with_vat = subtotal + vat_amount
    mun_tax = _d(municipal_tax)
    grand_total = total_with_vat + mun_tax

    def _f3(d: Decimal) -> float:
        return float(d.quantize(_d("0.001"), rounding=ROUND_HALF_UP))

    def _f2(d: Decimal) -> float:
        return float(d.quantize(_d("0.01"), rounding=ROUND_HALF_UP))

    return {
        DATA_VT_CONSUMPTION: _f3(vt),
        DATA_NT_CONSUMPTION: _f3(nt),
        DATA_TOTAL_CONSUMPTION: _f3(total_kwh),
        DATA_VT_BLOCK1_KWH: _f3(b1_kwh),
        DATA_VT_BLOCK2_KWH: _f3(b2_kwh),
        DATA_VT_BLOCK3_KWH: _f3(b3_kwh),
        DATA_VT_BLOCK4_KWH: _f3(b4_kwh),
        DATA_VT_BLOCK1_COST: _f2(b1_cost),
        DATA_VT_BLOCK2_COST: _f2(b2_cost),
        DATA_VT_BLOCK3_COST: _f2(b3_cost),
        DATA_VT_BLOCK4_COST: _f2(b4_cost),
        DATA_VT_COST: _f2(vt_cost),
        DATA_NT_COST: _f2(nt_cost),
        DATA_ENERGY_COST: _f2(energy_cost),
        DATA_TD_COST: _f2(td_cost),
        DATA_NETWORK_ACCESS: _f2(net_access),
        DATA_SUBTOTAL: _f2(subtotal),
        DATA_VAT_AMOUNT: _f2(vat_amount),
        DATA_TOTAL_WITH_VAT: _f2(total_with_vat),
        DATA_MUNICIPAL_TAX: _f2(mun_tax),
        DATA_TOTAL_COST: _f2(grand_total),
    }


class EnergyInvoiceCoordinator(DataUpdateCoordinator):
    """Persistent billing periods. Config entry settings never overwrite live state."""
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, update_interval: timedelta):
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=update_interval)
        self.entry = entry
        self._store = Store(hass, STORAGE_VERSION, f"{STORAGE_KEY}_{entry.entry_id}")
        self._stored_data = {}
        self._lock = asyncio.Lock()
        self._loaded = False
        self._boundary_cache = {}
        self._daily_cache = {}
        self._last_recovery = None

    def _get_cfg(self, key, default=None):
        return self.entry.options.get(key, self.entry.data.get(key, default))

    def _get_entity_ids(self):
        return (self._get_cfg(CONF_PEAK_ENTITY) or self._get_cfg(CONF_VT_SENSOR),
                self._get_cfg(CONF_OFFPEAK_ENTITY) or self._get_cfg(CONF_NT_SENSOR))

    def _get_tariff_params(self):
        return {key: float(self._get_cfg(key, default)) for key, default in {
            CONF_VT_BLOCK1_RATE: DEFAULT_VT_BLOCK1_RATE,
            CONF_VT_BLOCK2_RATE: DEFAULT_VT_BLOCK2_RATE,
            CONF_VT_BLOCK3_RATE: DEFAULT_VT_BLOCK3_RATE,
            CONF_VT_BLOCK4_RATE: DEFAULT_VT_BLOCK4_RATE,
            CONF_NT_RATE: DEFAULT_NT_RATE, CONF_TD_RATE: DEFAULT_TD_RATE,
            CONF_NETWORK_ACCESS: DEFAULT_NETWORK_ACCESS,
            CONF_VAT_PERCENT: DEFAULT_VAT_PERCENT,
            CONF_MUNICIPAL_TAX: DEFAULT_MUNICIPAL_TAX,
        }.items()}

    @staticmethod
    def _value(state):
        if state is None:
            raise ValueError("Meter reading missing")
        value = float(state.state)
        unit = state.attributes.get("unit_of_measurement")
        if unit == "Wh":
            value /= 1000
        elif unit == "MWh":
            value *= 1000
        elif unit != "kWh":
            raise ValueError("Energy sensor must report Wh, kWh or MWh")
        return consumption(value, 0)

    def _get_sensor_value(self, entity_id):
        if not entity_id:
            return 0.0
        try:
            return self._value(self.hass.states.get(entity_id))
        except (ValueError, TypeError):
            return None

    async def _load(self):
        if not self._loaded:
            self._stored_data = await self._store.async_load() or {}
            self._loaded = True

    async def _save(self):
        await self._store.async_save(self._stored_data)

    def _scheduled_end(self, start):
        return scheduled_boundary(start, int(self._get_cfg(CONF_BILLING_DAY, DEFAULT_BILLING_DAY)),
                                  self._get_cfg("standard_30_days", True)) - timedelta(days=1)

    async def _get_raw_historical_value(self, entity_id, target_date):
        """Last recorded state at or before local midnight, never a later reading."""
        if not entity_id:
            return 0.0
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.history import state_changes_during_period
        tz = dt_util.get_default_time_zone()
        boundary = dt_util.as_utc(datetime.combine(target_date, time.min, tzinfo=tz))
        try:
            states = await get_instance(self.hass).async_add_executor_job(
                partial(state_changes_during_period, self.hass, boundary,
                        boundary + timedelta(seconds=1), entity_id,
                        no_attributes=False, include_start_time_state=True))
            values = [s for s in states.get(entity_id, []) if s.last_updated <= boundary]
            if not values:
                return None
            return self._value(max(values, key=lambda s: s.last_updated))
        except Exception as err:
            _LOGGER.warning("Missing boundary reading for %s at %s: %s", entity_id, target_date, err)
            return None

    async def _statistic_boundary(self, target_date, entities=None):
        """Fetch completed hourly state and reset-adjusted sum in kWh."""
        entities = tuple(entities if entities is not None else self._get_entity_ids())
        key = (target_date, entities)
        if key in self._boundary_cache:
            return self._boundary_cache[key]
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.statistics import statistics_during_period
        boundary = dt_util.as_utc(datetime.combine(
            target_date, time.min, tzinfo=dt_util.get_default_time_zone()))
        ids = {entity for entity in entities if entity}
        try:
            stats = await get_instance(self.hass).async_add_executor_job(
                partial(statistics_during_period, self.hass,
                        boundary - timedelta(hours=1), boundary, ids, "hour",
                        {"energy": "kWh"}, {"state", "sum"}))
            result = {e: statistic_at_boundary(stats.get(e, []), boundary.timestamp())
                      for e in ids}
            if all(value is not None for value in result.values()):
                self._boundary_cache[key] = result
            return result
        except Exception as err:
            _LOGGER.debug("Long-term statistics unavailable at %s: %s", target_date, err)
            return {}

    async def _get_historical_value(self, entity_id, target_date):
        if not entity_id:
            return 0.0
        raw = await self._get_raw_historical_value(entity_id, target_date)
        if raw is not None:
            return raw
        stat = (await self._statistic_boundary(target_date)).get(entity_id)
        return stat["state"] if stat is not None else None

    def _daily_mode(self):
        return bool(self._get_cfg("daily_grid", False))

    def _daily_reading(self, entity, today):
        if not entity:
            return 0.0
        state = self.hass.states.get(entity)
        if state is None:
            raise ValueError(f"Daily meter unavailable: {entity}")
        reset = state.attributes.get("last_reset")
        if reset:
            parsed = reset if isinstance(reset, datetime) else dt_util.parse_datetime(str(reset))
            if parsed is None or dt_util.as_local(parsed).date() != today or dt_util.as_local(parsed).hour != 0:
                raise ValueError(f"Daily meter has not reset today: {entity}")
        return self._value(state)

    @staticmethod
    def _midnight(day):
        return dt_util.as_utc(datetime.combine(day, time.min, tzinfo=dt_util.get_default_time_zone()))

    @staticmethod
    def _previous_day_reading(state, boundary_day):
        """Utility Meter's last_period belongs to the preceding midnight cycle."""
        if state is None:
            return None
        attrs = state.attributes
        if attrs.get("meter_period") not in (None, "daily"):
            return None
        reset = attrs.get("last_reset")
        parsed = reset if isinstance(reset, datetime) else dt_util.parse_datetime(str(reset)) if reset else None
        if parsed is None:
            return None
        local = dt_util.as_local(parsed)
        if local.date() != boundary_day or local.hour != 0 or local.minute > 5:
            return None
        try:
            return daily_number(attrs.get("last_period"), attrs.get("unit_of_measurement"))
        except (ValueError, TypeError):
            return None

    async def _completed_daily_totals(self, entities, start, boundary, *, consumer_fallback=False):
        """Prefer recorded daily totals; optionally recover Home/EV from sums."""
        if boundary <= start:
            return [0.0 for _ in entities], "daily_meter"
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.history import state_changes_during_period
        from homeassistant.components.recorder.statistics import statistics_during_period
        recorder = get_instance(self.hass)
        days = [start+timedelta(days=i) for i in range((boundary-start).days)]
        totals, sources = [], set()
        for entity in entities:
            if not entity:
                totals.append(0.0)
                continue
            # Yesterday's final reading is available immediately after reset,
            # even before the Recorder's last hourly bucket has been compiled.
            state = self.hass.states.get(entity)
            last = self._previous_day_reading(state, dt_util.now().date())
            yesterday = dt_util.now().date()-timedelta(days=1)
            # Fallback only for identified daily, total_increasing Utility Meters.
            # Separate cache namespace so estimates cannot leak into Grid billing.
            allow_sum = (consumer_fallback and state is not None and last is not None
                         and state.attributes.get("state_class") == "total_increasing")
            def cache_key(day):
                return (entity, day, bool(consumer_fallback))
            if last is not None and yesterday in days:
                self._daily_cache[cache_key(yesterday)] = (last,"daily_last_period")
            missing = [day for day in days if cache_key(day) not in self._daily_cache]
            if missing:
                # Recover recorded reset attributes where raw history still exists.
                try:
                    raw = await recorder.async_add_executor_job(
                        partial(state_changes_during_period, self.hass,
                                self._midnight(min(missing)+timedelta(days=1)),
                                self._midnight(max(missing)+timedelta(days=1))+timedelta(minutes=6),
                                entity, no_attributes=False, include_start_time_state=True))
                    missing_set = set(missing)
                    for record in raw.get(entity, []):
                        attrs = record.attributes
                        reset = attrs.get("last_reset")
                        parsed = reset if isinstance(reset, datetime) else dt_util.parse_datetime(str(reset)) if reset else None
                        if parsed is None:
                            continue
                        reset_day = dt_util.as_local(parsed).date()
                        day = reset_day-timedelta(days=1)
                        if day not in missing_set or cache_key(day) in self._daily_cache:
                            continue
                        reading = self._previous_day_reading(record, reset_day)
                        if reading is not None:
                            self._daily_cache[cache_key(day)] = (reading,"daily_last_period")
                except Exception as err:
                    _LOGGER.debug("Daily raw history unavailable for %s: %s",entity,err)
                missing = [day for day in missing if cache_key(day) not in self._daily_cache]
            if missing:
                try:
                    stats = await recorder.async_add_executor_job(
                        partial(statistics_during_period, self.hass,
                                self._midnight(min(missing)) - (timedelta(hours=1) if allow_sum else timedelta()),
                                self._midnight(max(missing)+timedelta(days=1)),
                                {entity}, "hour", {"energy":"kWh"}, {"state", "sum"} if allow_sum else {"state"}))
                except Exception as err:
                    raise ValueError(f"{entity}: Recorder daily history unavailable: {err}") from err
                # Group by local day of the hour's end, minus a small epsilon.
                from .history_recovery import timestamp
                by_day = {}
                for row in stats.get(entity, []):
                    try:
                        day = dt_util.as_local(datetime.fromtimestamp(timestamp(row["end"])-0.001, tz=timezone.utc)).date()
                        by_day.setdefault(day, []).append(row)
                    except (ValueError, TypeError, KeyError, OverflowError):
                        continue
                for day in missing:
                    try:
                        value = hourly_day_total(by_day.get(day, []), self._midnight(day).timestamp(),
                                                 self._midnight(day+timedelta(days=1)).timestamp())
                    except ValueError as err:
                        if not allow_sum:
                            raise ValueError(f"{entity} / {day}: {err}") from err
                        try:
                            # Include the bucket ending at the opening midnight,
                            # plus the day's own buckets. Never add raw states.
                            rows = by_day.get(day-timedelta(days=1), []) + by_day.get(day, [])
                            value = hourly_day_sum(rows, self._midnight(day).timestamp(),
                                                   self._midnight(day+timedelta(days=1)).timestamp())
                        except ValueError as fallback_err:
                            raise ValueError(f"{entity} / {day}: {err}; {fallback_err}") from fallback_err
                        self._daily_cache[cache_key(day)] = (value,"daily_statistics_sum_estimate")
                    else:
                        self._daily_cache[cache_key(day)] = (value,"daily_hourly_state_estimate")
            readings = [self._daily_cache[cache_key(day)] for day in days]
            totals.append(math.fsum(v for v,_ in readings))
            sources.update(source for _,source in readings)
        return totals, "+".join(sorted(sources))

    async def _daily_range(self, entities, start, end):
        """Inclusive local dates; completed hourly sums plus today's live state."""
        today = dt_util.now().date()
        if not start <= end <= today:
            raise ValueError("Invalid daily range")
        boundary = min(end + timedelta(days=1), today)
        if boundary == start:
            amounts = [0.0 for e in entities]
        else:
            amounts, _ = await self._historical_consumption(start, boundary, entities, daily=True)
        if end == today:
            amounts = [daily_total(a, self._daily_reading(e, today))
                       for a,e in zip(amounts, entities)]
        return amounts

    async def _consumer_completed_totals(self, entities, start, boundary):
        """Recover each consumer independently, using whole-period sums only
        when an internal daily boundary is missing."""
        totals, sources = [], set()
        for entity in entities:
            try:
                values, source = await self._completed_daily_totals(
                    (entity,), start, boundary, consumer_fallback=True)
                value = values[0]
            except ValueError as err:
                if "Incomplete" not in str(err):
                    raise
                state = self.hass.states.get(entity)
                if (state is None or state.attributes.get("state_class") != "total_increasing"
                        or self._previous_day_reading(state, dt_util.now().date()) is None):
                    raise
                from homeassistant.components.recorder import get_instance
                from homeassistant.components.recorder.statistics import statistics_during_period
                first, last = self._midnight(start), self._midnight(boundary)
                # Query one extra opening hour. This can bridge a missing
                # internal midnight without guessing the consumption of a day.
                stats = await get_instance(self.hass).async_add_executor_job(
                    partial(statistics_during_period, self.hass,
                            first-timedelta(hours=1), last, {entity},
                            "hour", {"energy":"kWh"}, {"sum"}))
                try:
                    value = bounded_sum_delta(
                        stats.get(entity, []), first.timestamp(), last.timestamp(),
                        day_key=lambda ts: dt_util.as_local(
                            datetime.fromtimestamp(ts, tz=timezone.utc)).date())
                except ValueError as fallback_err:
                    raise ValueError(
                        f"{entity} / {start} to {boundary}: {fallback_err}") from fallback_err
                source = "period_statistics_sum_estimate"
            totals.append(value)
            sources.update(source.split("+"))
        return totals, "+".join(sorted(sources))

    async def _consumer_details(self, start, end, grid, bill, tariffs=None):
        entities = tuple(self._get_cfg(k) for k in CONSUMER_KEYS)
        if not any(entities):
            return {"status": "not_configured"}
        if not all(entities) or len(set(entities)) != 4 or set(entities).intersection(self._get_entity_ids()):
            return {"status": "needs_attention", "error": "Select four distinct Home/EV daily sensors"}
        try:
            today = dt_util.now().date()
            if not start <= end <= today:
                raise ValueError("Invalid daily range")
            boundary = min(end + timedelta(days=1), today)
            values, source = await self._consumer_completed_totals(
                entities, start, boundary)
            if end == today:
                values = [daily_total(a, self._daily_reading(e, today))
                          for a,e in zip(values, entities)]
            result = allocate(grid, values[:2], values[2:],
                              self._get_cfg("home_includes_ev", False), bill,
                              (tariffs or self._get_tariff_params())[CONF_VAT_PERCENT])
            return {"status":"ok", "history_source":source,
                    "history_estimated":"estimate" in source, **result}
        except Exception as err:
            # Consumer attribution is optional and must never invalidate Grid billing.
            _LOGGER.debug("EVN consumer attribution unavailable", exc_info=True)
            return {"status":"needs_attention", "error":str(err)}

    async def _historical_consumption(self, start, boundary, entities=None, daily=None):
        entities = tuple(entities if entities is not None else self._get_entity_ids())
        daily = self._daily_mode() if daily is None else daily
        if daily:
            return await self._completed_daily_totals(entities, start, boundary)
        first = await self._statistic_boundary(start, entities)
        last = await self._statistic_boundary(boundary, entities)
        amounts, sources = [], []
        for entity in entities:
            if not entity:
                amounts.append(0.0)
                continue
            a, b = first.get(entity), last.get(entity)
            if a is not None and b is not None and a["sum"] is not None and b["sum"] is not None:
                try:
                    amounts.append(historical_delta(a, b))
                except ValueError as err:
                    raise ValueError(f"{entity} / {start} to {boundary}: {err}; enable Daily mode for daily meters") from err
                sources.append("long_term_statistics")
            else:
                opening = await self._get_historical_value(entity, start)
                closing = await self._get_historical_value(entity, boundary)
                if opening is None or closing is None:
                    raise ValueError("Missing historical boundaries")
                amounts.append(consumption(closing, opening))
                sources.append("meter_boundary_estimate")
        return amounts, "+".join(sorted(set(sources)))

    async def _recover_history(self, active_start):
        """Idempotently recover completed cycles; gaps never block later cycles."""
        today = dt_util.now().date()
        key = (today, active_start, self._get_entity_ids(), self._get_cfg(CONF_BILLING_DAY, 1),
               self._get_cfg("standard_30_days", True), tuple(self._get_cfg(k) for k in CONSUMER_KEYS))
        if self._last_recovery == key:
            return
        self._last_recovery = key
        day = int(self._get_cfg(CONF_BILLING_DAY, 1))
        # Recover up to 12 months, independent of the old integration start date.
        # Keep the first period partial if the old configuration began mid-cycle.
        standard = self._get_cfg("standard_30_days", True)
        start = active_start
        if standard:
            start -= timedelta(days=360)
        else:
            for _ in range(12):
                last_day = start.replace(day=1) - timedelta(days=1)
                start = last_day.replace(day=min(day, last_day.day))
        # For a mid-month current start, also consider the preceding cycle boundary.
        configured = self._get_cfg(CONF_PERIOD_START_DATE)
        if configured:
            configured_date = date.fromisoformat(configured)
            if start < configured_date < active_start:
                start = configured_date
        history = self._stored_data.setdefault(DATA_PERIOD_HISTORY, [])
        valid_history, _ = nonoverlapping_history(history, active_start.isoformat())
        gaps = []
        for first, boundary in completed_periods(start, active_start, day,
                lambda first, day: scheduled_boundary(first, day, standard)):
            end = boundary - timedelta(days=1)
            if any(overlaps(r, first, end) for r in valid_history):
                continue
            try:
                (vt, nt), source = await self._historical_consumption(first, boundary)
                tariff = self._get_tariff_params()
                days = (boundary - first).days
                bill = calculate_evn_bill(vt, nt, billing_days=days, **tariff)
                record = {**bill, "period_start": first.isoformat(),
                    "period_end": end.isoformat(), DATA_DAYS_IN_PERIOD: days,
                    "total_kwh": bill[DATA_TOTAL_CONSUMPTION], "vt_kwh": vt, "nt_kwh": nt,
                    "tariffs": tariff, "source": source, "estimated": True,
                    "tariff_basis": "current_config_not_historical_verified"}
                history.append(record)
                valid_history.append(record)
            except (ValueError, TypeError, KeyError) as err:
                gaps.append({"start": first.isoformat(), "end": end.isoformat(), "reason": str(err)})
        history.sort(key=lambda r: (r.get("period_end", "") or "", r.get("period_start", "") or ""))
        valid_history, _ = nonoverlapping_history(history, active_start.isoformat())
        for record in valid_history:
            if not all(self._get_cfg(k) for k in CONSUMER_KEYS):
                break
            if (record.get("consumer_breakdown") or {}).get("status") == "ok":
                continue
            if not record.get("tariffs"):
                continue
            try:
                grid = (float(record["vt_kwh"]), float(record["nt_kwh"]))
                record["consumer_breakdown"] = await self._consumer_details(
                    date.fromisoformat(record["period_start"]), date.fromisoformat(record["period_end"]),
                    grid, record, record["tariffs"])
            except (ValueError, TypeError, KeyError):
                continue
        self._stored_data["history_gaps"] = gaps
        # Previous bill must be immediately adjacent, not merely the latest available.
        previous_end = (active_start - timedelta(days=1)).isoformat()
        previous = next((r for r in reversed(valid_history) if r.get("period_end") == previous_end), None)
        self._stored_data[DATA_PREVIOUS_MONTH_COST] = previous.get("total_cost") if previous else None
        self._stored_data[DATA_PREVIOUS_MONTH_CONSUMPTION] = previous.get("total_kwh") if previous else None
        await self._save()

    def _history_attributes(self):
        active = self._stored_data.get("active_period") or {}
        history, excluded = nonoverlapping_history(self._stored_data.get(DATA_PERIOD_HISTORY, []), active.get("start", dt_util.now().date().isoformat()))
        return {
            "invoice_history": [
                {k: r.get(k) for k in ("period_start", "period_end", "total_cost",
                    "total_kwh", "vt_kwh", "nt_kwh", "source", "estimated", "tariff_basis", "consumer_breakdown")}
                for r in history[-24:]],
            "history_gaps": self._stored_data.get("history_gaps", []),
            "history_conflicts": [{k: r.get(k) for k in ("period_start","period_end","total_cost")} for r in excluded[-24:]],
            "recovered_period_count": sum(bool(r.get("source")) for r in history),
        }

    async def _boundary_values(self, start):
        peak, offpeak = self._get_entity_ids()
        values = [await self._get_historical_value(entity, start) for entity in (peak, offpeak)]
        if any(v is None for v in values):
            raise ValueError(f"Missing meter history at {start}; enter opening readings in Settings")
        return values

    async def _ensure_period(self, today):
        active = self._stored_data.get("active_period")
        revision = self._get_cfg(CONF_PERIOD_REVISION, "legacy")
        entities = list(self._get_entity_ids())
        if active and active.get("revision") == revision and active.get("entities") == entities and bool(active.get("daily_grid", False)) == self._daily_mode():
            return active
        start = date.fromisoformat(self._get_cfg(CONF_PERIOD_START_DATE, today.isoformat()))
        raw_end = self._get_cfg(CONF_PERIOD_END_DATE)
        end = date.fromisoformat(raw_end) if raw_end else self._scheduled_end(start)
        if start > today or end < start or (end - start).days > 62:
            raise ValueError("Invalid billing dates; correct the current period in Settings")
        manual = [self._get_cfg(CONF_OPENING_PEAK), self._get_cfg(CONF_OPENING_OFFPEAK)]
        # Migration: recover older cycles independently of current-period initialization.
        # Never apply a months-old opening reading to the new month.
        if not active and (self._daily_mode() or all(v is None for v in manual)) and self._get_cfg(CONF_AUTO_RESET, True):
            while today > end:
                start = end + timedelta(days=1)
                end = self._scheduled_end(start)
            await self._recover_history(start)
        if self._daily_mode():
            opening = [0.0, 0.0]
        elif any(v is not None for v in manual):
            opening = []
            for entity, supplied in zip(entities, manual):
                if not entity:
                    opening.append(0.0)
                elif supplied is None:
                    value = await self._get_historical_value(entity, start)
                    if value is None:
                        raise ValueError("Enter opening readings for both configured meters")
                    opening.append(value)
                else:
                    opening.append(consumption(float(supplied), 0))
        elif active and active["start"] == start.isoformat() and active.get("entities") == entities and not active.get("daily_grid", False):
            opening = active["opening"]
        else:
            # Legacy snapshots were captured at installation, not at selected midnight.
            # Reconstruct the opening from history instead of treating them as verified.
            opening = await self._boundary_values(start)
        current = [self._get_sensor_value(e) for e in entities]
        if any(v is None for v in current):
            raise ValueError("Meter unavailable")
        for value, baseline in zip(current, opening):
            consumption(value, baseline)
        if active and active["start"] != start.isoformat():
            self._stored_data.setdefault("reconciliation_log", []).append(active)
        active = {"start": start.isoformat(), "end": end.isoformat(), "opening": opening,
                  "entities": entities, "revision": revision, "last": opening, "daily_grid": self._daily_mode()}
        self._stored_data["active_period"] = active
        await self._save()
        return active

    async def _archive(self, active, boundary, readings, provisional=False):
        start = date.fromisoformat(active["start"])
        days = (boundary - start).days
        if days < 1:
            raise ValueError("A period must have at least one day")
        vt, nt = [consumption(v, b) for v, b in zip(readings, active["opening"])]
        tariff = self._get_tariff_params()
        bill = calculate_evn_bill(vt, nt, billing_days=days, **tariff)
        record = {**bill, DATA_PERIOD_START: start.isoformat(),
                  DATA_PERIOD_END: (boundary - timedelta(days=1)).isoformat(),
                  DATA_DAYS_IN_PERIOD: days, "tariffs": tariff,
                  "total_kwh": bill[DATA_TOTAL_CONSUMPTION],
                  "vt_kwh": vt, "nt_kwh": nt, "estimated": bool(provisional),
                  "source": "scheduled_estimate" if provisional else "manual_close"}
        record["consumer_breakdown"] = await self._consumer_details(start, boundary-timedelta(days=1), (vt,nt), bill, tariff)
        history = self._stored_data.setdefault(DATA_PERIOD_HISTORY, [])
        if not any(r.get("period_start") == record[DATA_PERIOD_START] and
                   r.get("period_end") == record[DATA_PERIOD_END] and not r.get("estimated")
                   for r in history):
            history.append(record)
        self._stored_data[DATA_PREVIOUS_MONTH_COST] = bill[DATA_TOTAL_COST]
        self._stored_data[DATA_PREVIOUS_MONTH_CONSUMPTION] = bill[DATA_TOTAL_CONSUMPTION]
        active = {**active, "start": boundary.isoformat(),
                  "end": self._scheduled_end(boundary).isoformat(),
                  "opening": [0.0, 0.0] if self._daily_mode() else readings,
                  "last": [0.0, 0.0] if self._daily_mode() else readings}
        self._stored_data["active_period"] = active
        await self._save()
        if self._get_cfg(CONF_NOTIFY_ON_PERIOD_END, False):
            try:
                await self.hass.services.async_call("notify",
                    self._get_cfg(CONF_NOTIFY_SERVICE, "notify.notify").removeprefix("notify."),
                    {"title": "Energy Invoice MK", "message":
                     f"{record[DATA_PERIOD_START]} – {record[DATA_PERIOD_END]}: {bill[DATA_TOTAL_COST]:.2f} MKD"})
            except Exception:
                _LOGGER.warning("Period archived; notification failed", exc_info=True)
        return active

    def _status(self, message):
        # Retain previous display values, explicitly mark them stale; never substitute zero.
        return {**(self.data or self._stored_data.get("last_display", {})),
                **self._history_attributes(),
                "billing_status": "needs_attention", "billing_error": str(message),
                "daily_grid": self._daily_mode(),
                "consumer_entities": {key: self._get_cfg(key) for key in CONSUMER_KEYS},
                "home_includes_ev": bool(self._get_cfg("home_includes_ev", False)),
                "grid_migration_status": getattr(self, "_grid_migration_note", None),
                "_diag_peak_entity": self._get_entity_ids()[0],
                "_diag_offpeak_entity": self._get_entity_ids()[1],
                "_diag_sensor_available": False}

    async def _async_update_data(self):
        async with self._lock:
            await self._load()
            try:
                now = dt_util.now()
                today = now.date()
                active = await self._ensure_period(today)
                entities = self._get_entity_ids()
                current = [self._get_sensor_value(e) for e in entities]
                if any(v is None for v in current):
                    raise ValueError("One or more meters unavailable; last valid bill retained")
                if self._get_cfg(CONF_AUTO_RESET, True):
                    while today > date.fromisoformat(active["end"]):
                        boundary = date.fromisoformat(active["end"]) + timedelta(days=1)
                        if self._daily_mode():
                            values, _ = await self._historical_consumption(date.fromisoformat(active["start"]), boundary)
                        else:
                            values = await self._boundary_values(boundary)
                            for value, baseline, latest in zip(values, active["opening"], current):
                                consumption(value, baseline)
                                consumption(latest, value)
                        active = await self._archive(active, boundary, values, provisional=True)
                start, end = date.fromisoformat(active["start"]), date.fromisoformat(active["end"])
                if today > end:
                    raise ValueError("Billing period ended; enable automatic reset or close it manually")
                if self._daily_mode():
                    vt, nt = await self._daily_range(entities, start, today)
                else:
                    for value, last in zip(current, active["last"]):
                        consumption(value, last)
                    vt, nt = [consumption(v, b) for v, b in zip(current, active["opening"])]
                # Historical backfill must not prevent the active bill calculation.
                try:
                    await self._recover_history(start)
                except Exception as err:
                    _LOGGER.warning("Historical recovery deferred: %s", err)
                    self._last_recovery = None
                tariff = self._get_tariff_params()
                elapsed_days = (today - start).days + 1
                elapsed_fraction = (today - start).days + (now.hour * 3600 + now.minute * 60 + now.second) / 86400
                planned = (end - start).days + 1
                metrics = control_metrics(vt, nt, elapsed_fraction, planned,
                    float(self._get_cfg(CONF_TARGET_PERCENT, 90)),
                    float(self._get_cfg(CONF_VT_SHARE_TARGET, 40)),
                    int(self._get_cfg(CONF_TARGET_BLOCK, 2)))
                # The live bill prices consumption to date using the planned full
                # cycle's blocks. On close, _archive uses the actual cycle length.
                bill = calculate_evn_bill(vt, nt, billing_days=planned, **tariff)
                forecast = calculate_evn_bill(metrics["vt_forecast"], metrics["nt_forecast"],
                                              billing_days=planned, **tariff)
                plan_bill = calculate_evn_bill(vt, nt, billing_days=planned, **tariff)
                history, _ = nonoverlapping_history(self._stored_data.get(DATA_PERIOD_HISTORY, []), start.isoformat())
                year = [r for r in history if str(r.get("period_start", "")).startswith(str(today.year))
                        and str(r.get("period_end", "")).startswith(str(today.year))
                        and str(r.get("period_end", "")) < start.isoformat()]
                prev_cost = self._stored_data.get(DATA_PREVIOUS_MONTH_COST)
                prev_kwh = self._stored_data.get(DATA_PREVIOUS_MONTH_CONSUMPTION)
                result = {**bill, **metrics, **self._history_attributes(),
                    DATA_PERIOD_START: start.isoformat(), DATA_PERIOD_END: end.isoformat(),
                    DATA_DAYS_IN_PERIOD: elapsed_days,
                    "billing_status": "ok", "billing_error": "",
                    "next_reset": (end + timedelta(days=1)).isoformat(),
                    "planned_cost_so_far": plan_bill[DATA_TOTAL_COST],
                    "standard_30_days": self._get_cfg("standard_30_days", True),
                    DATA_ESTIMATED_MONTHLY: forecast[DATA_TOTAL_COST],
                    DATA_DAILY_AVERAGE_COST: round(bill[DATA_TOTAL_COST] / elapsed_days, 2),
                    DATA_PREVIOUS_MONTH_COST: prev_cost, DATA_PREVIOUS_MONTH_CONSUMPTION: prev_kwh,
                    DATA_PREVIOUS_PERIOD_COST: prev_cost, DATA_PREVIOUS_PERIOD_CONSUMPTION: prev_kwh,
                    DATA_THIS_YEAR_COST: round(sum(r.get("total_cost", 0) for r in year) + bill[DATA_TOTAL_COST], 2)
                        if start.year == today.year else None,
                    DATA_THIS_YEAR_CONSUMPTION: round(sum(r.get("total_kwh", 0) for r in year) + vt + nt, 3)
                        if start.year == today.year else None,
                    DATA_LAST_30_DAYS_COST: None, DATA_LAST_30_DAYS_CONSUMPTION: None,
                    "history_coverage": "archived periods only; may be incomplete",
                    "daily_history_source": ("daily meter; hourly state fallback is an estimate"
                                             if self._daily_mode() else "cumulative"),
                    "last_updated": now.isoformat(),
                    "_diag_sensor_available": True,
                    "_diag_peak_entity": entities[0], "_diag_offpeak_entity": entities[1],
                    "_diag_current_peak_kwh": current[0], "_diag_current_offpeak_kwh": current[1],
                    "_diag_snapshot_peak_kwh": active["opening"][0],
                    "_diag_snapshot_offpeak_kwh": active["opening"][1],
                    **tariff}
                result["consumer_entities"] = {key: self._get_cfg(key) for key in CONSUMER_KEYS}
                result["home_includes_ev"] = bool(self._get_cfg("home_includes_ev", False))
                result["consumer_breakdown"] = await self._consumer_details(start, today, (vt, nt), bill)
                try:
                    result["consumer_forecast"] = project_allocation(
                        (vt,nt), (metrics["vt_forecast"],metrics["nt_forecast"]),
                        result["consumer_breakdown"], forecast, tariff[CONF_VAT_PERCENT])
                except (ValueError, TypeError, KeyError):
                    result["consumer_forecast"] = {"status":"needs_attention"}
                result["daily_grid"] = self._daily_mode()
                # Optional today card: a missing midnight boundary must not block the invoice.
                result["today_status"] = "ok"
                try:
                    if self._daily_mode():
                        today_vt, today_nt = [self._daily_reading(e, today) for e in entities]
                    else:
                        midnight = await self._boundary_values(today)
                        today_vt, today_nt = [consumption(v, b) for v, b in zip(current, midnight)]
                        if today_vt > vt + 0.001 or today_nt > nt + 0.001:
                            raise ValueError("Today exceeds current-period consumption")
                    days_left = (end - today).days + 1
                    daily_budget = max(0, metrics["vt_target"] - (vt - today_vt)) / days_left
                    result.update({"today_vt": round(today_vt,3), "today_nt": round(today_nt,3),
                        "today_vt_budget": round(daily_budget,3),
                        "today_vt_remaining": round(max(0,daily_budget-today_vt),3)})
                except Exception as err:
                    result["today_status"] = "needs_attention"
                    result["today_error"] = str(err)
                active["last"] = current
                self._stored_data["last_display"] = result
                await self._save()
                return result
            except (ValueError, TypeError, KeyError) as err:
                _LOGGER.debug("Billing needs attention: %s", err)
                return self._status(err)

    async def async_close_billing_period(self, new_start_date=None):
        async with self._lock:
            await self._load()
            today = dt_util.now().date()
            active = await self._ensure_period(today)
            boundary = new_start_date or today
            if boundary > today or boundary <= date.fromisoformat(active["start"]):
                raise ValueError("Choose a completed billing period ending before today")
            if self._daily_mode():
                readings, _ = await self._historical_consumption(date.fromisoformat(active['start']), boundary)
            else:
                readings = await self._boundary_values(boundary)
            await self._archive(active, boundary, readings)
        await self.async_refresh()

    async def async_reset_period(self):
        await self.async_close_billing_period()

    async def async_calculate_period(self, start_date, end_date):
        today = dt_util.now().date()
        if not start_date <= end_date <= today:
            raise ValueError("Invalid dates")
        days = (end_date - start_date).days + 1
        if days > 62:
            raise ValueError("Use archived invoices for multi-period totals")
        if self._daily_mode():
            vt, nt = await self._daily_range(self._get_entity_ids(), start_date, end_date)
        elif end_date < today:
            (vt, nt), _ = await self._historical_consumption(start_date, end_date + timedelta(days=1))
        else:
            opening = await self._boundary_values(start_date)
            closing = [self._get_sensor_value(e) for e in self._get_entity_ids()]
            if any(v is None for v in closing):
                raise ValueError("Missing closing readings")
            vt, nt = [consumption(v, b) for v, b in zip(closing, opening)]
        bill = calculate_evn_bill(vt, nt, billing_days=days, **self._get_tariff_params())
        details = await self._consumer_details(start_date, end_date, (vt, nt), bill)
        return {**bill, "consumer_breakdown": details, "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
                "days": days, "peak_kwh": round(vt, 3), "offpeak_kwh": round(nt, 3),
                "total_kwh": bill[DATA_TOTAL_CONSUMPTION], "peak_cost": bill[DATA_VT_COST],
                "offpeak_cost": bill[DATA_NT_COST], "vat": bill[DATA_VAT_AMOUNT],
                "network_access": bill[DATA_NETWORK_ACCESS], "municipal_tax": bill[DATA_MUNICIPAL_TAX],
                "daily_average_kwh": round((vt + nt) / days, 3),
                "daily_average_cost": round(bill[DATA_TOTAL_COST] / days, 2),
                "estimate": True}

    async def async_generate_invoice(self, month=None, year=None):
        from .invoice import generate_pdf_invoice
        now = dt_util.now()
        month, year = month or now.month, year or now.year
        async with self._lock:
            await self._load()
            if (year, month) == (now.year, now.month) and self.data and self.data.get("billing_status") == "ok":
                data = self.data
                tariff = self._get_tariff_params()
            else:
                matches = [r for r in self._stored_data.get(DATA_PERIOD_HISTORY, [])
                           if str(r.get("period_end", "")).startswith(f"{year:04d}-{month:02d}") and "tariffs" in r]
                if len(matches) != 1:
                    raise ValueError("No unique archived invoice for requested month")
                data = matches[0]
                tariff = data["tariffs"]
            cfg = {**self.entry.data, **self.entry.options, **tariff}
            path = self.hass.config.path(INVOICE_DIR, f"energy_invoice_{self.entry.entry_id}_{year}_{month:02d}.pdf")
            await self.hass.async_add_executor_job(partial(os.makedirs, os.path.dirname(path), exist_ok=True))
            await self.hass.async_add_executor_job(generate_pdf_invoice, path, data, cfg, month, year)
            return path
