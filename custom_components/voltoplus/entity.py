"""Shared entity helpers."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class VoltoPlusEntity(CoordinatorEntity):
    """Base entity for the ÖkoFEN EVCC meter simulator."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator, entry_id: str, suggested_object_id: str
    ) -> None:
        super().__init__(coordinator)
        self._suggested_object_id = suggested_object_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="ÖkoFEN EVCC Zähler Simulator",
            manufacturer="ÖkoFEN / EVCC (simuliert)",
            model="Virtueller Netz-Zähler",
        )

    @property
    def suggested_object_id(self) -> str:
        """Return the stable entity ID object part independent of translations."""
        return self._suggested_object_id
