"""VoltoPlus simulator integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import (
    CONF_BIND_ADDRESS,
    CONF_PORT,
    DEFAULT_BIND_ADDRESS,
    DEFAULT_PORT,
    DOMAIN,
    PLATFORMS,
)
from .coordinator import VoltoPlusCoordinator
from .http_server import VoltoPlusHttpServer

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the integration."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a configured simulator."""
    coordinator = VoltoPlusCoordinator(hass)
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
            f"Cannot bind VoltoPlus simulator to {bind_address}:{port}: {err}"
        ) from err

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "coordinator": coordinator,
        "server": server,
    }
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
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
        await runtime["server"].async_stop()
        if not hass.data[DOMAIN]:
            hass.data.pop(DOMAIN)
    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the integration when listener options change."""
    await hass.config_entries.async_reload(entry.entry_id)
