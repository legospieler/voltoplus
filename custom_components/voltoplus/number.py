"""Number platform."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, UnitOfPower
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
    """Set up number entities."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities(
        [
            VoltoPlusPowerNumber(coordinator, entry.entry_id),
            VoltoPlusVariationNumber(coordinator, entry.entry_id),
        ]
    )


class VoltoPlusPowerNumber(VoltoPlusEntity, NumberEntity):
    """Signed active power setpoint."""

    _attr_native_min_value = -10000
    _attr_native_max_value = 10000
    _attr_native_step = 50
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_mode = NumberMode.BOX
    _attr_translation_key = "power_setpoint"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_power_setpoint"

    @property
    def native_value(self):
        """Return configured power."""
        return self.coordinator.power_w

    async def async_set_native_value(self, value: float) -> None:
        """Update simulated power."""
        await self.coordinator.async_set_power(value)


class VoltoPlusVariationNumber(VoltoPlusEntity, NumberEntity):
    """Random variation around the configured power setpoint."""

    _attr_native_min_value = 0
    _attr_native_max_value = 20
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER
    _attr_translation_key = "variation"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_variation"

    @property
    def native_value(self):
        """Return configured variation."""
        return self.coordinator.variation_percent

    async def async_set_native_value(self, value: float) -> None:
        """Update random variation."""
        await self.coordinator.async_set_variation(value)
