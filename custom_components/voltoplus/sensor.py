"""Sensor platform."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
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
    """Set up sensors."""
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime["coordinator"]
    server = runtime["server"]
    descriptions = [
        ("voltage_l1", "U1", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, None),
        ("voltage_l2", "U2", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, None),
        ("voltage_l3", "U3", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, None),
        ("current_l1", "I1", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, None),
        ("current_l2", "I2", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, None),
        ("current_l3", "I3", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, None),
        ("active_power", "P", UnitOfPower.WATT, SensorDeviceClass.POWER, None),
        ("energy_import", "energy_import_kwh", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        ("energy_export", "energy_export_kwh", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        ("heater_actual_power", "heater_actual_power_w", UnitOfPower.WATT, SensorDeviceClass.POWER, None),
        ("heater_offset", "heater_offset_w", UnitOfPower.WATT, SensorDeviceClass.POWER, None),
    ]
    entities = [
        VoltoPlusSensor(coordinator, entry.entry_id, *description)
        for description in descriptions
    ]
    entities.append(VoltoPlusHttpDiagnosticsSensor(server, coordinator, entry.entry_id))
    async_add_entities(entities)


class VoltoPlusSensor(VoltoPlusEntity, SensorEntity):
    """A simulated or mirrored measurement sensor."""

    def __init__(
        self,
        coordinator,
        entry_id: str,
        translation_key: str,
        data_key: str,
        unit: str,
        device_class,
        state_class,
    ) -> None:
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_{translation_key}"
        self._attr_translation_key = translation_key
        self._data_key = data_key
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = state_class

    @property
    def native_value(self):
        """Return the current measurement."""
        return self.coordinator.data.get(self._data_key)


class VoltoPlusHttpDiagnosticsSensor(VoltoPlusEntity, SensorEntity):
    """Expose incoming HTTP request diagnostics."""

    def __init__(self, server, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id)
        self.server = server
        self._attr_unique_id = f"{entry_id}_http_requests"
        self._attr_translation_key = "http_requests"
        self._attr_icon = "mdi:lan-connect"

    @property
    def native_value(self) -> int:
        """Return the total number of requests since this integration setup."""
        return self.server.request_count

    @property
    def extra_state_attributes(self) -> dict:
        """Return recent requests and unexpected request counters."""
        return {
            "unerwartete_anfragen": self.server.unexpected_request_count,
            "letzte_anfrage": self.server.last_request,
            "letzte_unerwartete_anfrage": self.server.last_unexpected_request,
            "letzte_20_anfragen": self.server.recent_requests,
        }
