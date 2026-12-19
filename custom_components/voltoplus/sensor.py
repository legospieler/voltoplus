"""Sensor platform."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import (
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPower,
)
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
    """Set up the seven measurements provided to the VoltoPlus API."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    descriptions = [
        ("voltage_l1", "U1", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE),
        ("voltage_l2", "U2", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE),
        ("voltage_l3", "U3", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE),
        ("current_l1", "I1", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT),
        ("current_l2", "I2", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT),
        ("current_l3", "I3", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT),
        ("active_power", "P", UnitOfPower.WATT, SensorDeviceClass.POWER),
    ]
    async_add_entities(
        VoltoPlusSensor(coordinator, entry.entry_id, *description)
        for description in descriptions
    )


class VoltoPlusSensor(VoltoPlusEntity, SensorEntity):
    """Expose one calculated VoltoPlus measurement."""

    def __init__(
        self,
        coordinator,
        entry_id: str,
        translation_key: str,
        data_key: str,
        unit: str,
        device_class,
    ) -> None:
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_{translation_key}"
        self._attr_translation_key = translation_key
        self._data_key = data_key
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class

    @property
    def native_value(self):
        """Return the calculated measurement."""
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.get(self._data_key)
