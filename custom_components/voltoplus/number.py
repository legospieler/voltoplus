"""Number platform."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfElectricCurrent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_HEATER_MAX_CURRENT_A, DOMAIN
from .entity import VoltoPlusEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up EVCC's heater current target number."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities([VoltoPlusHeaterTargetCurrentNumber(coordinator, entry.entry_id)])


class VoltoPlusHeaterTargetCurrentNumber(VoltoPlusEntity, NumberEntity):
    """Three-phase heater target current expected by EVCC."""

    _attr_native_min_value = 0
    _attr_native_max_value = DEFAULT_HEATER_MAX_CURRENT_A
    _attr_native_step = 0.1
    _attr_suggested_display_precision = 1
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_mode = NumberMode.BOX
    _attr_translation_key = "heater_max_current"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "voltoplus_heater_max_current")
        self._attr_unique_id = f"{entry_id}_heater_max_current"

    @property
    def native_value(self) -> float:
        """Return EVCC's requested maximum current in amperes."""
        return self.coordinator.heater_target_current_a

    async def async_set_native_value(self, value: float) -> None:
        """Apply EVCC's requested maximum current in amperes."""
        await self.coordinator.async_set_heater_target_current(value)
