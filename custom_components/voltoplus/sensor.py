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
    """Set up measurements and the EVCC heating status."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    measurements = [
        ("voltage_l1", "U1", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE),
        ("voltage_l2", "U2", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE),
        ("voltage_l3", "U3", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE),
        ("current_l1", "I1", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT),
        ("current_l2", "I2", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT),
        ("current_l3", "I3", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT),
        ("active_power", "P", UnitOfPower.WATT, SensorDeviceClass.POWER),
    ]
    async_add_entities(
        [
            *(
                VoltoPlusSensor(coordinator, entry.entry_id, *description)
                for description in measurements
            ),
            VoltoPlusHeaterStatusSensor(coordinator, entry.entry_id),
        ]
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
        super().__init__(coordinator, entry_id, f"voltoplus_{translation_key}")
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


class VoltoPlusHeaterStatusSensor(VoltoPlusEntity, SensorEntity):
    """Expose ÖkoFEN's B/C heating status for EVCC."""

    _attr_translation_key = "heater_status"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "voltoplus_status")
        self._attr_unique_id = f"{entry_id}_heater_status"

    @property
    def native_value(self):
        """Return B for standby and C while ÖkoFEN reports heating."""
        if self.coordinator.data is None:
            return "B"
        return self.coordinator.data.get("heater_status", "B")
