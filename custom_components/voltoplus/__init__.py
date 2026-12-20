"""VoltoPlus integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_BIND_ADDRESS,
    CONF_PORT,
    CONF_POWER2HEAT_POWER_ENTITY,
    CONF_POWER_OFFSET_ENTITY,
    DEFAULT_BIND_ADDRESS,
    DEFAULT_PORT,
    DOMAIN,
    PLATFORMS,
)
from .coordinator import VoltoPlusCoordinator
from .http_server import VoltoPlusHttpServer
from .modbus_server import VoltoPlusModbusServer

_LOGGER = logging.getLogger(__name__)

_OBSOLETE_ENTITY_KEYS = {
    "energy_import",
    "energy_export",
    "heater_actual_power",
    "heater_offset",
    "power_setpoint",
    "variation",
    "manual_voltage_l1",
    "manual_voltage_l2",
    "manual_voltage_l3",
    "manual_current_l1",
    "manual_current_l2",
    "manual_current_l3",
    "manual_active_power",
    "enabled",
    "manual_mode",
    "heater_target_power",
}


def _remove_obsolete_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove entity-registry entries no longer provided by this integration."""
    registry = er.async_get(hass)
    obsolete_unique_ids = {
        f"{entry.entry_id}_{key}" for key in _OBSOLETE_ENTITY_KEYS
    }
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id in obsolete_unique_ids:
            registry.async_remove(entity.entity_id)


_ENTITY_ID_MIGRATIONS = {
    "heater_status": "sensor.voltoplus_status",
    "voltage_l1": "sensor.voltoplus_voltage_l1",
    "voltage_l2": "sensor.voltoplus_voltage_l2",
    "voltage_l3": "sensor.voltoplus_voltage_l3",
    "current_l1": "sensor.voltoplus_current_l1",
    "current_l2": "sensor.voltoplus_current_l2",
    "current_l3": "sensor.voltoplus_current_l3",
    "active_power": "sensor.voltoplus_active_power",
    "http_requests": "sensor.voltoplus_http_requests",
    "heater_enabled": "binary_sensor.voltoplus_heater_enabled",
    "heater_enable": "switch.voltoplus_heater_enable",
    "heater_max_current": "number.voltoplus_heater_max_current",
}


def _migrate_entity_ids(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Move existing entities to the stable IDs provided by this integration."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        suffix = entity.unique_id.removeprefix(f"{entry.entry_id}_")
        new_entity_id = _ENTITY_ID_MIGRATIONS.get(suffix)
        if not new_entity_id or entity.entity_id == new_entity_id:
            continue

        existing = registry.async_get(new_entity_id)
        if existing is not None and existing.id != entity.id:
            _LOGGER.warning(
                "Cannot rename %s to %s: the target entity ID is already in use",
                entity.entity_id,
                new_entity_id,
            )
            continue

        registry.async_update_entity(entity.entity_id, new_entity_id=new_entity_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the VoltoPlus HTTP endpoint and calculated measurements."""
    _remove_obsolete_entities(hass, entry)
    _migrate_entity_ids(hass, entry)

    power_offset_entity_id = entry.options.get(
        CONF_POWER_OFFSET_ENTITY,
        entry.data.get(CONF_POWER_OFFSET_ENTITY),
    )
    power2heat_power_entity_id = entry.options.get(
        CONF_POWER2HEAT_POWER_ENTITY,
        entry.data.get(CONF_POWER2HEAT_POWER_ENTITY),
    )
    coordinator = VoltoPlusCoordinator(
        hass, power_offset_entity_id, power2heat_power_entity_id
    )
    await coordinator.async_config_entry_first_refresh()

    bind_address = entry.options.get(
        CONF_BIND_ADDRESS,
        entry.data.get(CONF_BIND_ADDRESS, DEFAULT_BIND_ADDRESS),
    )
    port = entry.options.get(
        CONF_PORT,
        entry.data.get(CONF_PORT, DEFAULT_PORT),
    )
    server = VoltoPlusHttpServer(hass, coordinator, bind_address, port)
    try:
        await server.async_start()
    except OSError as err:
        raise ConfigEntryNotReady(
            f"Cannot bind VoltoPlus endpoint to {bind_address}:{port}: {err}"
        ) from err

    modbus_server = VoltoPlusModbusServer(bind_address, coordinator)
    await modbus_server.async_start()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "coordinator": coordinator,
        "server": server,
        "modbus_server": modbus_server,
    }
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        await modbus_server.async_stop()
        await server.async_stop()
        hass.data[DOMAIN].pop(entry.entry_id, None)
        if not hass.data[DOMAIN]:
            hass.data.pop(DOMAIN)
        raise

    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        runtime = hass.data[DOMAIN].pop(entry.entry_id)
        await runtime["modbus_server"].async_stop()
        await runtime["server"].async_stop()
        if not hass.data[DOMAIN]:
            hass.data.pop(DOMAIN)
    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the integration when listener options change."""
    await hass.config_entries.async_reload(entry.entry_id)
