"""Config flow for Energy Invoice MK - EVN Macedonia."""
from __future__ import annotations

import voluptuous as vol
from datetime import date, timedelta
from uuid import uuid4
from .billing import scheduled_boundary
from .period_settings import suggested_end
from .advanced import CONSUMER_KEYS
from .grid_migration import ORIGINAL_GRID
from .const import (CONF_BILLING_DAY, DEFAULT_BILLING_DAY, CONF_PERIOD_END_DATE,
    CONF_AUTO_RESET, CONF_TARGET_PERCENT, CONF_VT_SHARE_TARGET, CONF_TARGET_BLOCK,
    CONF_PERIOD_REVISION, CONF_OPENING_PEAK, CONF_OPENING_OFFPEAK)
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.util import dt as dt_util
from homeassistant.helpers import selector

from .const import (
    CONF_CONSUMER_ADDRESS,
    CONF_CONSUMER_NAME,
    CONF_METER_NUMBER,
    CONF_MUNICIPAL_TAX,
    CONF_NETWORK_ACCESS,
    CONF_NOTIFY_ON_PERIOD_END,
    CONF_NOTIFY_SERVICE,
    CONF_NT_RATE,
    CONF_OFFPEAK_ENTITY,
    CONF_PEAK_ENTITY,
    CONF_PERIOD_START_DATE,
    CONF_SNAPSHOT_OFFPEAK,
    CONF_SNAPSHOT_PEAK,
    CONF_TD_RATE,
    CONF_VAT_PERCENT,
    CONF_VT_BLOCK1_RATE,
    CONF_VT_BLOCK2_RATE,
    CONF_VT_BLOCK3_RATE,
    CONF_VT_BLOCK4_RATE,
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
)


def _energy_sensor_selector() -> selector.EntitySelector:
    return selector.EntitySelector(
        selector.EntitySelectorConfig(domain="sensor")
    )


def _advanced_fields(cfg):
    fields = {
        vol.Required("daily_grid", default=cfg.get("daily_grid", False)): bool,
        vol.Required("home_includes_ev", default=cfg.get("home_includes_ev", False)): bool,
    }
    for key in CONSUMER_KEYS:
        value = cfg.get(key)
        fields[vol.Optional(key, default=value) if value else vol.Optional(key)] = _energy_sensor_selector()
    return fields


def _normalize_grid_mode(cfg):
    """The known original pair is cumulative, never midnight-reset daily."""
    cfg = dict(cfg)
    if (cfg.get(CONF_PEAK_ENTITY), cfg.get(CONF_OFFPEAK_ENTITY)) == ORIGINAL_GRID:
        cfg["daily_grid"] = False
    return cfg


def _sensor_error(cfg):
    grid = [cfg.get(CONF_PEAK_ENTITY), cfg.get(CONF_OFFPEAK_ENTITY)]
    consumers = [cfg.get(k) for k in CONSUMER_KEYS]
    selected = [v for v in grid + consumers if v]
    if len(set(selected)) != len(selected):
        return "duplicate_sensors"
    if cfg.get("daily_grid") and not all(grid):
        return "daily_grid_requires_pair"
    if any(consumers) and not all(consumers):
        return "consumer_requires_pairs"
    return None


def _number(min_val: float, max_val: float, step: float | str = "any") -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=min_val,
            max=max_val,
            step=step,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def _read_sensor_float(hass, entity_id: str | None) -> float | None:
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in ("unavailable", "unknown", ""):
        return None
    try:
        return float(state.state)
    except (ValueError, TypeError):
        return None


class EnergyInvoiceMKConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow for Energy Invoice MK."""

    VERSION = 2

    def __init__(self) -> None:
        self._data: dict = {}

    async def async_step_user(self, user_input=None):
        """Step 1: Consumer info."""
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_sensors()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CONSUMER_NAME): str,
                    vol.Required(CONF_CONSUMER_ADDRESS): str,
                    vol.Optional(CONF_METER_NUMBER, default=""): str,
                }
            ),
        )

    async def async_step_sensors(self, user_input=None):
        """Step 2: Select peak (VT) and off-peak (NT) accumulative energy sensors."""
        errors: dict = {}
        if user_input is not None:
            user_input = _normalize_grid_mode(user_input)
            peak = user_input.get(CONF_PEAK_ENTITY) or None
            offpeak = user_input.get(CONF_OFFPEAK_ENTITY) or None
            if _sensor_error(user_input):
                errors["base"] = _sensor_error(user_input)
            elif peak or offpeak:
                self._data[CONF_PEAK_ENTITY] = peak
                self._data[CONF_OFFPEAK_ENTITY] = offpeak
                self._data.update({k: v for k,v in user_input.items() if k in (*CONSUMER_KEYS, 'daily_grid', 'home_includes_ev')})
                return await self.async_step_tariffs()
            else:
                errors["base"] = "no_sensor_selected"

        defaults = ORIGINAL_GRID if all(self.hass.states.get(e) is not None for e in ORIGINAL_GRID) else (None, None)
        return self.async_show_form(
            step_id="sensors",
            data_schema=vol.Schema(
                {
                    (vol.Optional(CONF_PEAK_ENTITY, default=defaults[0]) if defaults[0] else vol.Optional(CONF_PEAK_ENTITY)): _energy_sensor_selector(),
                    (vol.Optional(CONF_OFFPEAK_ENTITY, default=defaults[1]) if defaults[1] else vol.Optional(CONF_OFFPEAK_ENTITY)): _energy_sensor_selector(),
                    **_advanced_fields({"daily_grid": False}),
                }
            ),
            errors=errors,
        )

    async def async_step_tariffs(self, user_input=None):
        """Step 3: Tariff rates (pre-filled with EVN Macedonia 2026 values)."""
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_billing()

        return self.async_show_form(
            step_id="tariffs",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_VT_BLOCK1_RATE, default=DEFAULT_VT_BLOCK1_RATE): _number(0, 50),
                    vol.Required(CONF_VT_BLOCK2_RATE, default=DEFAULT_VT_BLOCK2_RATE): _number(0, 50),
                    vol.Required(CONF_VT_BLOCK3_RATE, default=DEFAULT_VT_BLOCK3_RATE): _number(0, 50),
                    vol.Required(CONF_VT_BLOCK4_RATE, default=DEFAULT_VT_BLOCK4_RATE): _number(0, 100),
                    vol.Required(CONF_NT_RATE, default=DEFAULT_NT_RATE): _number(0, 50),
                    vol.Required(CONF_TD_RATE, default=DEFAULT_TD_RATE): _number(0, 20),
                    vol.Required(CONF_NETWORK_ACCESS, default=DEFAULT_NETWORK_ACCESS): _number(0, 5000, 0.01),
                    vol.Required(CONF_VAT_PERCENT, default=DEFAULT_VAT_PERCENT): _number(0, 50, 0.5),
                    vol.Required(CONF_MUNICIPAL_TAX, default=DEFAULT_MUNICIPAL_TAX): _number(0, 5000, 0.01),
                }
            ),
        )

    async def async_step_billing(self, user_input=None):
        """Choose the start; calculate the end in the next form."""
        if user_input is not None:
            self._data.update(user_input)
            self._data.pop(CONF_PERIOD_END_DATE, None)
            if not _valid_dates(self._data):
                return self.async_show_form(step_id="billing", data_schema=_billing_schema(self._data),
                                            errors={"base": "invalid_dates"})
            return await self.async_step_billing_end()

        return self.async_show_form(step_id="billing", data_schema=_billing_schema({}))

    async def async_step_billing_end(self, user_input=None):
        end = suggested_end(self._data)
        if user_input is not None:
            selected = user_input.get(CONF_PERIOD_END_DATE, end)
            result = {**self._data, CONF_PERIOD_END_DATE: selected}
            if _valid_dates(result):
                result[CONF_PERIOD_REVISION] = uuid4().hex
                return self.async_create_entry(title=result.get(CONF_CONSUMER_NAME, "Energy Invoice MK"), data=result)
            return self.async_show_form(step_id="billing_end", data_schema=_end_schema(selected),
                                        errors={"base": "invalid_dates"}, description_placeholders=_date_description(self._data))
        return self.async_show_form(step_id="billing_end", data_schema=_end_schema(end),
                                    description_placeholders=_date_description(self._data))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return EnergyInvoiceMKOptionsFlow(config_entry)


def _valid_dates(values):
    try:
        start = date.fromisoformat(values[CONF_PERIOD_START_DATE])
        end = date.fromisoformat(values[CONF_PERIOD_END_DATE]) if values.get(CONF_PERIOD_END_DATE) else (
            scheduled_boundary(start, int(values.get(CONF_BILLING_DAY, 1)),
                               values.get('standard_30_days', True)) - timedelta(days=1))
        return start <= dt_util.now().date() and 0 <= (end - start).days <= 62
    except (ValueError, KeyError, TypeError):
        return False


def _billing_schema(values):
    schema = {
        vol.Required(CONF_PERIOD_START_DATE, default=values.get(CONF_PERIOD_START_DATE, dt_util.now().date().isoformat())): selector.DateSelector(),
        vol.Required('standard_30_days', default=values.get('standard_30_days', True)): bool,
        vol.Required(CONF_BILLING_DAY, default=values.get(CONF_BILLING_DAY, 1)): _number(1, 31, 1),
        vol.Required(CONF_AUTO_RESET, default=values.get(CONF_AUTO_RESET, True)): bool,
        vol.Required(CONF_TARGET_PERCENT, default=values.get(CONF_TARGET_PERCENT, 90)): _number(50, 100, 1),
        vol.Required(CONF_VT_SHARE_TARGET, default=values.get(CONF_VT_SHARE_TARGET, 40)): _number(0, 100, 1),
        vol.Required(CONF_TARGET_BLOCK, default=values.get(CONF_TARGET_BLOCK, 2)): _number(1, 2, 1),
        vol.Optional(CONF_OPENING_PEAK): _number(0, 100000000),
        vol.Optional(CONF_OPENING_OFFPEAK): _number(0, 100000000),
        vol.Optional(CONF_NOTIFY_ON_PERIOD_END, default=values.get(CONF_NOTIFY_ON_PERIOD_END, False)): bool,
        vol.Optional(CONF_NOTIFY_SERVICE, default=values.get(CONF_NOTIFY_SERVICE, "notify.notify")): str,
    }
    return vol.Schema(schema)


def _end_schema(end):
    return vol.Schema({vol.Required(CONF_PERIOD_END_DATE, default=end): selector.DateSelector()})


def _date_description(values):
    return {"start": values[CONF_PERIOD_START_DATE], "automatic_end": suggested_end(values)}


class EnergyInvoiceMKOptionsFlow(config_entries.OptionsFlow):
    """Editable tariffs, dates, targets and opening readings."""
    def __init__(self, config_entry):
        self._entry = config_entry
        self._pending = None
        self._previous = None
        self._active = None

    async def async_step_init(self, user_input=None):
        cfg = {**self._entry.data, **self._entry.options}
        coordinator = self.hass.data.get(DOMAIN, {}).get(self._entry.entry_id)
        active = coordinator._stored_data.get("active_period") if coordinator else None
        if active:
            cfg[CONF_PERIOD_START_DATE] = active["start"]
            cfg[CONF_PERIOD_END_DATE] = active["end"]
        errors = {}
        if user_input is not None:
            user_input = _normalize_grid_mode(user_input)
            user_input.pop(CONF_PERIOD_END_DATE, None)
            if not _valid_dates(user_input):
                errors["base"] = "invalid_dates"
            elif _sensor_error(user_input):
                errors["base"] = _sensor_error(user_input)
            elif not (user_input.get(CONF_PEAK_ENTITY) or user_input.get(CONF_OFFPEAK_ENTITY)):
                errors["base"] = "no_sensor_selected"
            else:
                self._pending = user_input
                self._previous = cfg
                self._active = active
                return await self.async_step_billing_end()

        fields = dict(_billing_schema(cfg).schema)
        fields.update(_advanced_fields(cfg))
        for key in (CONF_PEAK_ENTITY, CONF_OFFPEAK_ENTITY):
            value = cfg.get(key)
            fields[vol.Optional(key, default=value) if value else vol.Optional(key)] = _energy_sensor_selector()
        for key, default, high in (
            (CONF_VT_BLOCK1_RATE, DEFAULT_VT_BLOCK1_RATE, 50),
            (CONF_VT_BLOCK2_RATE, DEFAULT_VT_BLOCK2_RATE, 50),
            (CONF_VT_BLOCK3_RATE, DEFAULT_VT_BLOCK3_RATE, 50),
            (CONF_VT_BLOCK4_RATE, DEFAULT_VT_BLOCK4_RATE, 100),
            (CONF_NT_RATE, DEFAULT_NT_RATE, 50),
            (CONF_TD_RATE, DEFAULT_TD_RATE, 20),
            (CONF_NETWORK_ACCESS, DEFAULT_NETWORK_ACCESS, 5000),
            (CONF_VAT_PERCENT, DEFAULT_VAT_PERCENT, 100),
            (CONF_MUNICIPAL_TAX, DEFAULT_MUNICIPAL_TAX, 5000),
        ):
            fields[vol.Required(key, default=cfg.get(key, default))] = _number(0, high)
        return self.async_show_form(step_id="init", data_schema=vol.Schema(fields), errors=errors)


    async def async_step_billing_end(self, user_input=None):
        """Show the proposed inclusive end, editable for the actual EVN bill."""
        if self._pending is None:
            return await self.async_step_init()
        cfg = self._previous
        end = suggested_end(self._pending, cfg)
        errors = {}
        if user_input is not None:
            end = user_input.get(CONF_PERIOD_END_DATE, end)
            result = {**self._pending, CONF_PERIOD_END_DATE: end}
            if not _valid_dates(result):
                errors["base"] = "invalid_dates"
            else:
                for k in (CONF_PEAK_ENTITY, CONF_OFFPEAK_ENTITY, *CONSUMER_KEYS):
                    result.setdefault(k, None)
                source_keys = (CONF_PERIOD_START_DATE, CONF_PEAK_ENTITY, CONF_OFFPEAK_ENTITY, "daily_grid")
                source_changed = any(result.get(k) != cfg.get(k) for k in source_keys)
                schedule_keys = (CONF_PERIOD_END_DATE, CONF_BILLING_DAY, "standard_30_days")
                schedule_changed = any(result.get(k) != cfg.get(k) for k in schedule_keys)
                manual = any(k in result for k in (CONF_OPENING_PEAK, CONF_OPENING_OFFPEAK))
                if source_changed or schedule_changed or manual or not self._active:
                    result[CONF_PERIOD_REVISION] = uuid4().hex
                else:
                    result[CONF_PERIOD_REVISION] = cfg.get(CONF_PERIOD_REVISION, "legacy")
                # Prevent stale opening readings from entry.data from applying to
                # a different period or meter. Preserve verified openings if only
                # the current period end or unrelated settings are edited.
                for k in (CONF_OPENING_PEAK, CONF_OPENING_OFFPEAK):
                    if k not in result:
                        result[k] = (None if source_changed or manual or schedule_changed
                                     else cfg.get(k))
                return self.async_create_entry(title="", data=result)
        return self.async_show_form(step_id="billing_end", data_schema=_end_schema(end),
                                    errors=errors, description_placeholders=_date_description(self._pending))
