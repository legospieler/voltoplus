"""Binary sensor platform."""

from homeassistant.components.binary_sensor import BinarySensorEntity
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
    """Set up the heater enabled feedback entity."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities([VoltoPlusHeaterEnabledBinarySensor(coordinator, entry.entry_id)])


class VoltoPlusHeaterEnabledBinarySensor(VoltoPlusEntity, BinarySensorEntity):
    """Report whether the heater is enabled for EVCC."""

    _attr_translation_key = "heater_enabled"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "voltoplus_heater_enabled")
        self._attr_unique_id = f"{entry_id}_heater_enabled"

    @property
    def is_on(self) -> bool:
        """Return whether the heater is enabled."""
        return self.coordinator.heater_enabled
