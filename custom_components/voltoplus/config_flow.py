"""Config flow for VoltoPlus."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback

from .const import (
    CONF_BIND_ADDRESS,
    CONF_PORT,
    DEFAULT_BIND_ADDRESS,
    DEFAULT_PORT,
    DOMAIN,
)


class VoltoPlusConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the initial VoltoPlus configuration."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Configure the local HTTP listener."""
        if user_input is not None:
            await self.async_set_unique_id("voltoplus_local_simulator")
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title="VoltoPlus", data=user_input)

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_BIND_ADDRESS, default=DEFAULT_BIND_ADDRESS
                ): str,
                vol.Required(
                    CONF_PORT, default=DEFAULT_PORT
                ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Return the options flow."""
        return VoltoPlusOptionsFlow(config_entry)


class VoltoPlusOptionsFlow(config_entries.OptionsFlow):
    """Handle HTTP listener options."""

    def __init__(self, config_entry):
        self.config_entry = config_entry

    async def async_step_init(self, user_input=None):
        """Allow changing the listener address and port."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current_address = self.config_entry.options.get(
            CONF_BIND_ADDRESS,
            self.config_entry.data.get(CONF_BIND_ADDRESS, DEFAULT_BIND_ADDRESS),
        )
        current_port = self.config_entry.options.get(
            CONF_PORT, self.config_entry.data.get(CONF_PORT, DEFAULT_PORT)
        )
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_BIND_ADDRESS, default=current_address
                ): str,
                vol.Required(
                    CONF_PORT, default=current_port
                ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
