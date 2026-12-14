"""Native date selection for the EVN calculator."""
from homeassistant.components.date import DateEntity
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from .calculator import calculator_device
from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    calculator = hass.data[DOMAIN][entry.entry_id].calculator
    async_add_entities([CalculatorDate(calculator, "start"), CalculatorDate(calculator, "end")])


class CalculatorDate(DateEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, calculator, field):
        self.calculator = calculator
        self.field = field
        self._attr_name = f"EVN Calculator {field.title()} Date"
        self._attr_unique_id = f"{calculator.entry.entry_id}_evn_calculator_{field}"
        self.entity_id = f"date.evn_calculator_{field}"
        self._attr_device_info = calculator_device(calculator.entry)

    @property
    def native_value(self):
        return getattr(self.calculator, self.field)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(
            self.hass, self.calculator.signal, self.async_write_ha_state))

    async def async_set_value(self, value):
        if self.field == "start":
            self.calculator.select(value, self.calculator.end)
        else:
            self.calculator.select(self.calculator.start, value)
