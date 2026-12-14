"""Built-in period calculator; no input helpers or scripts required."""
from __future__ import annotations

from datetime import date, timedelta
import logging

from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.util import dt as dt_util
from .const import CONF_CONSUMER_NAME, DOMAIN

_LOGGER = logging.getLogger(__name__)


def preset_dates(today: date, previous_month: bool = False):
    if previous_month:
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    return today - timedelta(days=29), today


def valid_range(start: date, end: date, today: date) -> bool:
    return start <= end <= today and (end - start).days < 62


class Calculator:
    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.hass = coordinator.hass
        self.entry = coordinator.entry
        self.signal = f"{DOMAIN}_calculator_{self.entry.entry_id}"
        self.start, self.end = preset_dates(dt_util.now().date())
        self.result = {}
        self.status = "idle"
        self.error = ""
        self.running = False
        self.revision = 0

    def notify(self):
        async_dispatcher_send(self.hass, self.signal)

    def select(self, start, end):
        self.start, self.end = start, end
        self.revision += 1
        self.result = {}
        self.status = "idle"
        self.error = ""
        self.notify()

    def preset(self, previous_month=False):
        self.select(*preset_dates(dt_util.now().date(), previous_month))

    async def calculate(self):
        if self.running:
            return
        start, end, revision = self.start, self.end, self.revision
        if not valid_range(start, end, dt_util.now().date()):
            self.result = {}
            self.status = "error"
            self.error = "Choose a completed or current range of at most 62 days."
            self.notify()
            return
        self.running = True
        self.result = {}
        self.error = ""
        self.status = "calculating"
        self.notify()
        try:
            async with self.coordinator._lock:
                result = await self.coordinator.async_calculate_period(start, end)
            if revision == self.revision:
                self.result = result
                self.status = "ok"
        except Exception as err:
            _LOGGER.debug("EVN period calculator failed", exc_info=True)
            if revision == self.revision:
                self.status = "error"
                self.error = str(err)[:500]
        finally:
            self.running = False
            self.notify()


def calculator_device(entry):
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.data.get(CONF_CONSUMER_NAME, "EVN Meter"),
        manufacturer="EVN Macedonia",
        model="Energy Invoice MK",
        entry_type="service",
    )
