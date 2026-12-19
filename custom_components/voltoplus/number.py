"""Number platform."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfPower
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import VoltoPlusEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the EVCC power target."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities([VoltoPlusHeaterTargetNumber(coordinator, entry.entry_id)])


class VoltoPlusHeaterTargetNumber(VoltoPlusEntity, NumberEntity):
    """Power target written by EVCC and used for all measurements."""

    _attr_native_min_value = 0
    _attr_native_max_value = 9000
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_mode = NumberMode.BOX
    _attr_translation_key = "heater_target_power"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_heater_target_power"

    @property
    def native_value(self):
        """Return the current EVCC target."""
        return self.coordinator.heater_target_power_w

    async def async_set_native_value(self, value: float) -> None:
        """Apply a new EVCC target."""
        await self.coordinator.async_set_heater_target_power(value)
