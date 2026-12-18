"""HTTP API server emulating the VoltoPlus values endpoint."""

from __future__ import annotations

import logging

from aiohttp import web
from homeassistant.core import HomeAssistant

from .const import API_HEALTH_PATH, API_VALUES_PATH

_LOGGER = logging.getLogger(__name__)


class VoltoPlusHttpServer:
    """Own a small standalone HTTP listener for the simulator."""

    def __init__(self, hass: HomeAssistant, coordinator, bind_address: str, port: int):
        self.coordinator = coordinator
        self.bind_address = bind_address
        self.port = port
        self._runner: web.AppRunner | None = None

    async def async_start(self) -> None:
        """Start listening for incoming VoltoPlus requests."""
        app = web.Application()
        app.router.add_get(API_VALUES_PATH, self._handle_values)
        app.router.add_get(API_HEALTH_PATH, self._handle_health)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, self.bind_address, self.port, reuse_address=True)
        try:
            await site.start()
        except OSError:
            await self._runner.cleanup()
            self._runner = None
            raise
        _LOGGER.info("VoltoPlus simulator listening on http://%s:%s", self.bind_address, self.port)

    async def async_stop(self) -> None:
        """Stop the HTTP listener."""
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
            _LOGGER.info("VoltoPlus simulator HTTP listener stopped")

    async def _handle_values(self, request: web.Request) -> web.Response:
        """Return current simulated measurement values."""
        data = self.coordinator.data or {}
        # Keep the wire payload small until the Pelletronic contract is verified.
        payload = {key: data[key] for key in ("U1", "U2", "U3", "I1", "I2", "I3", "P") if key in data}
        return web.json_response(payload)

    async def _handle_health(self, request: web.Request) -> web.Response:
        """Return local health status."""
        return web.json_response({"status": "ok", "enabled": self.coordinator.enabled, "port": self.port})
