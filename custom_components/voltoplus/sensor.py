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
    """Set up measurements, heating status and HTTP diagnostics."""
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime["coordinator"]
    server = runtime["server"]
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
            VoltoPlusHttpDiagnosticsSensor(server, coordinator, entry.entry_id),
            VoltoPlusModbusDiagnosticsSensor(
                runtime["modbus_server"], coordinator, entry.entry_id
            ),
        ]
    )


class VoltoPlusSensor(VoltoPlusEntity, SensorEntity):
    """Expose one calculated VoltoPlus measurement."""

    def __init__(
        self, coordinator, entry_id: str, translation_key: str,
        data_key: str, unit: str, device_class,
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


class VoltoPlusHttpDiagnosticsSensor(VoltoPlusEntity, SensorEntity):
    """Expose full, bounded HTTP request and response diagnostics."""

    _attr_translation_key = "http_requests"
    _attr_icon = "mdi:lan-connect"

    def __init__(self, server, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "voltoplus_http_requests")
        self.server = server
        self._attr_unique_id = f"{entry_id}_http_requests"

    @property
    def native_value(self) -> int:
        """Return the total number of requests since this integration setup."""
        return self.server.request_count

    @property
    def extra_state_attributes(self) -> dict:
        """Return recent requests, including their parameters and response bodies."""
        return {
            "unerwartete_anfragen": self.server.unexpected_request_count,
            "letzte_20_anfragen": self.server.recent_requests,
            "maximal_gespeicherte_anfragen": 100,
        }

    async def async_added_to_hass(self) -> None:
        """Refresh the entity immediately whenever a request is recorded."""
        await super().async_added_to_hass()
        self.server.add_request_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        """Remove the HTTP listener callback."""
        self.server.remove_request_listener(self.async_write_ha_state)
        await super().async_will_remove_from_hass()


class VoltoPlusModbusDiagnosticsSensor(VoltoPlusEntity, SensorEntity):
    """Expose read-only Victron Modbus TCP connection and frame diagnostics."""

    _attr_translation_key = "modbus_requests"
    _attr_icon = "mdi:lan-connect"

    def __init__(self, server, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "voltoplus_modbus_requests")
        self.server = server
        self._attr_unique_id = f"{entry_id}_modbus_requests"

    @property
    def native_value(self) -> int:
        """Return the number of Modbus telegrams received since setup."""
        return self.server.telegram_count

    @property
    def extra_state_attributes(self) -> dict:
        """Return listener status and recent connection/frame events."""
        return {
            "listener_aktiv": self.server.listening,
            "port": self.server.port,
            "verbindungen": self.server.connection_count,
            "letzte_20_ereignisse": self.server.recent_events,
            "fehler": self.server.last_error,
            "antworten_gesendet": self.server.response_count,
            "schreibzugriffe_abgewiesen": self.server.rejected_write_count,
        }

    async def async_added_to_hass(self) -> None:
        """Refresh immediately whenever a Modbus event is recorded."""
        await super().async_added_to_hass()
        self.server.add_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        """Unregister the diagnostic callback."""
        self.server.remove_listener(self.async_write_ha_state)
        await super().async_will_remove_from_hass()
