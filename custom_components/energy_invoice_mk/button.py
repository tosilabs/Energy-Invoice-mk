"""Native EVN calculator actions."""
from homeassistant.components.button import ButtonEntity
from .calculator import calculator_device
from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    calculator = hass.data[DOMAIN][entry.entry_id].calculator
    async_add_entities([
        CalculatorButton(calculator, "calculate", "Calculate", "mdi:calculator"),
        CalculatorButton(calculator, "last_30_days", "Last 30 Days", "mdi:calendar-range"),
        CalculatorButton(calculator, "previous_month", "Previous Month", "mdi:calendar-arrow-left"),
    ])


class CalculatorButton(ButtonEntity):
    _attr_has_entity_name = True

    def __init__(self, calculator, key, label, icon):
        self.calculator = calculator
        self.key = key
        self._attr_name = f"EVN Calculator {label}"
        self._attr_icon = icon
        self._attr_unique_id = f"{calculator.entry.entry_id}_evn_calculator_{key}"
        self.entity_id = f"button.evn_calculator_{key}"
        self._attr_device_info = calculator_device(calculator.entry)

    async def async_press(self):
        if self.key == "calculate":
            await self.calculator.calculate()
        else:
            self.calculator.preset(previous_month=self.key == "previous_month")
