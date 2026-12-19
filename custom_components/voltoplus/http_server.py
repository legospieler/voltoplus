"""HTTP API server emulating the VoltoPlus values endpoint."""

from __future__ import annotations

import logging
import time
from collections import deque
from datetime import datetime

from aiohttp import web
from homeassistant.core import HomeAssistant

from .const import API_HEALTH_PATH, API_VALUES_PATH

_LOGGER = logging.getLogger(__name__)
MAX_REQUEST_HISTORY = 100
VISIBLE_REQUEST_HISTORY = 20
KNOWN_PATHS = {API_VALUES_PATH, API_HEALTH_PATH}


class VoltoPlusHttpServer:
    """Own a small standalone HTTP listener for the simulator."""

    def __init__(self, hass: HomeAssistant, coordinator, bind_address: str, port: int):
        self.coordinator = coordinator
        self.bind_address = bind_address
        self.port = port
        self._runner: web.AppRunner | None = None
        self._request_history: deque[dict] = deque(maxlen=MAX_REQUEST_HISTORY)
        self.request_count = 0
        self.unexpected_request_count = 0

    @property
    def recent_requests(self) -> list[dict]:
        """Return the most recent requests, newest first."""
        return list(reversed(self._request_history))[:VISIBLE_REQUEST_HISTORY]

    @property
    def last_request(self) -> dict | None:
        """Return the latest request."""
        return self.recent_requests[0] if self._request_history else None

    @property
    def last_unexpected_request(self) -> dict | None:
        """Return the latest request to an unknown path or unsupported method."""
        return next(
            (item for item in self.recent_requests if item["unexpected"]),
            None,
        )

    async def async_start(self) -> None:
        """Start listening for incoming VoltoPlus requests."""
        app = web.Application(middlewares=[self._request_logger])
        app.router.add_get(API_VALUES_PATH, self._handle_values)
        app.router.add_get(API_HEALTH_PATH, self._handle_health)
        # Catch every other path and method so probes and undocumented API calls
        # are visible in diagnostics instead of disappearing into access logs.
        app.router.add_route("*", "/{tail:.*}", self._handle_unknown)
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

    @web.middleware
    async def _request_logger(self, request: web.Request, handler) -> web.StreamResponse:
        """Record every request and its response without storing sensitive headers."""
        started = time.perf_counter()
        unexpected = request.path not in KNOWN_PATHS or request.method != "GET"
        try:
            response = await handler(request)
        except Exception:
            duration_ms = round((time.perf_counter() - started) * 1000, 1)
            self._record_request(
                request,
                status=500,
                response_bytes=0,
                duration_ms=duration_ms,
                unexpected=unexpected,
            )
            _LOGGER.exception("VoltoPlus HTTP request failed: %s %s", request.method, request.path_qs)
            raise

        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        body = getattr(response, "body", None)
        response_bytes = len(body) if isinstance(body, (bytes, bytearray)) else 0
        self._record_request(
            request,
            status=response.status,
            response_bytes=response_bytes,
            duration_ms=duration_ms,
            unexpected=unexpected,
        )
        log = _LOGGER.warning if unexpected else _LOGGER.info
        log(
            "VoltoPlus HTTP %s %s -> %s (%s bytes, %.1f ms)%s",
            request.method,
            request.path_qs,
            response.status,
            response_bytes,
            duration_ms,
            " [UNBEKANNT/UNERWARTET]" if unexpected else "",
        )
        return response

    def _record_request(
        self,
        request: web.Request,
        *,
        status: int,
        response_bytes: int,
        duration_ms: float,
        unexpected: bool,
    ) -> None:
        """Store a bounded, privacy-conscious request summary."""
        item = {
            "timestamp": datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "method": request.method,
            "path": request.path,
            "query_string": request.query_string,
            "http_version": f"{request.version.major}.{request.version.minor}",
            "client": request.remote,
            "host": request.headers.get("Host"),
            "user_agent": request.headers.get("User-Agent", "")[:200],
            "accept": request.headers.get("Accept", "")[:200],
            "content_type": request.headers.get("Content-Type"),
            "status": status,
            "response_bytes": response_bytes,
            "duration_ms": duration_ms,
            "unexpected": unexpected,
        }
        self._request_history.append(item)
        self.request_count += 1
        if unexpected:
            self.unexpected_request_count += 1

    async def _handle_values(self, request: web.Request) -> web.Response:
        """Return current simulated measurement values."""
        data = self.coordinator.data or {}
        # Keep the wire payload small until the Pelletronic contract is verified.
        payload = {key: data[key] for key in ("U1", "U2", "U3", "I1", "I2", "I3", "P") if key in data}
        return web.json_response(payload)

    async def _handle_health(self, request: web.Request) -> web.Response:
        """Return local health status."""
        return web.json_response({"status": "ok", "enabled": self.coordinator.enabled, "port": self.port})

    async def _handle_unknown(self, request: web.Request) -> web.Response:
        """Return 404 for undocumented paths and unsupported methods."""
        return web.json_response(
            {"error": "not_found", "path": request.path, "method": request.method},
            status=404,
        )
