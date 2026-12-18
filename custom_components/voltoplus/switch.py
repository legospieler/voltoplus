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
    """Set up switch entities."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities([VoltoPlusEnabledSwitch(coordinator, entry.entry_id)])


class VoltoPlusEnabledSwitch(VoltoPlusEntity, SwitchEntity):
    """Enable or disable simulated output."""

    _attr_translation_key = "enabled"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_enabled"

    @property
    def is_on(self) -> bool:
        """Return enabled state."""
        return self.coordinator.enabled

    async def async_turn_on(self, **kwargs) -> None:
        """Enable simulation."""
        await self.coordinator.async_set_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        """Disable simulation."""
        await self.coordinator.async_set_enabled(False)
