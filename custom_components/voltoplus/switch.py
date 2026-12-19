"""Switch platform."""

from homeassistant.components.switch import SwitchEntity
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
    """Set up the heater enable switch."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities([VoltoPlusHeaterEnableSwitch(coordinator, entry.entry_id)])


class VoltoPlusHeaterEnableSwitch(VoltoPlusEntity, SwitchEntity):
    """Control whether EVCC may request heater power."""

    _attr_translation_key = "heater_enable"
    _attr_icon = "mdi:heat-wave"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "voltoplus_heater_enable")
        self._attr_unique_id = f"{entry_id}_heater_enable"

    @property
    def is_on(self) -> bool:
        """Return whether heater output is enabled."""
        return self.coordinator.heater_enabled

    async def async_turn_on(self, **kwargs) -> None:
        """Allow the EVCC power target to reach the VoltoPlus API."""
        await self.coordinator.async_set_heater_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        """Force the VoltoPlus output to zero while retaining the target."""
        await self.coordinator.async_set_heater_enabled(False)
