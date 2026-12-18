"""Shared entity helpers."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class VoltoPlusEntity(CoordinatorEntity):
    """Base entity for simulator entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="VoltoPlus Simulator",
            manufacturer="my-PV (simulated)",
            model="VoltoPlus HTTP simulator",
        )
