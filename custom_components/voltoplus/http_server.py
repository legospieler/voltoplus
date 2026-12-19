"""HTTP API server providing the local VoltoPlus values endpoint."""

from __future__ import annotations

import json
import logging
import re
import time
from collections import deque
from datetime import datetime
from typing import Callable
from urllib.parse import parse_qsl

from aiohttp import web
from homeassistant.core import HomeAssistant

from .const import API_HEALTH_PATH, API_VALUES_PATH

API_ALL_PATH = "/all"

_LOGGER = logging.getLogger(__name__)
MAX_REQUEST_HISTORY = 100
VISIBLE_REQUEST_HISTORY = 20
MAX_DIAGNOSTIC_BODY_CHARS = 16000
KNOWN_PATHS = {API_VALUES_PATH, API_HEALTH_PATH, API_ALL_PATH}
_SENSITIVE_KEY = re.compile(r"(authorization|token|password|secret|cookie|api[_-]?key|credential)", re.I)


def _redact(value):
    """Mask sensitive values recursively before retaining diagnostic data."""
    if isinstance(value, dict):
        return {
            str(key): ("[REDACTED]" if _SENSITIVE_KEY.search(str(key)) else _redact(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, str) and len(value) > MAX_DIAGNOSTIC_BODY_CHARS:
        return value[:MAX_DIAGNOSTIC_BODY_CHARS] + "… [gekürzt]"
    return value


def _decode_payload(raw: bytes, content_type: str | None):
    """Decode a response body as JSON when possible, otherwise bounded text."""
    if not raw:
        return None
    text = raw.decode("utf-8", errors="replace")
    if content_type and "json" in content_type.lower():
        try:
            decoded = _redact(json.loads(text))
            serialized = json.dumps(decoded, ensure_ascii=False)
            if len(serialized) > MAX_DIAGNOSTIC_BODY_CHARS:
                return serialized[:MAX_DIAGNOSTIC_BODY_CHARS] + "… [gekürzt]"
            return decoded
        except (json.JSONDecodeError, TypeError):
            pass
    if len(text) > MAX_DIAGNOSTIC_BODY_CHARS:
        return text[:MAX_DIAGNOSTIC_BODY_CHARS] + "… [gekürzt]"
    return text


def _decode_request_body(raw: bytes, content_type: str | None):
    """Decode JSON and form request bodies while redacting sensitive parameters."""
    if content_type and "application/x-www-form-urlencoded" in content_type.lower():
        return [
            {
                "name": key,
                "value": "[REDACTED]" if _SENSITIVE_KEY.search(key) else value,
            }
            for key, value in parse_qsl(raw.decode("utf-8", errors="replace"), keep_blank_values=True)
        ]
    return _decode_payload(raw, content_type)


def _wire_number(value: float | int, multiplier: int = 1) -> str:
    """Format a VoltoPlus numeric field as the string used by its firmware."""
    return str(int(round(float(value) * multiplier)))


def build_values_payload(data: dict, now: datetime | None = None) -> dict:
    """Build the observed VoltoPlus /api/v1/values response."""
    now = now or datetime.now().astimezone()
    values = [
        {"id": "U1", "value": _wire_number(data.get("U1", 230.0), 100)},
        {"id": "U2", "value": _wire_number(data.get("U2", 230.0), 100)},
        {"id": "U3", "value": _wire_number(data.get("U3", 230.0), 100)},
        {"id": "I1", "value": _wire_number(data.get("I1", 0.0), 1000)},
        {"id": "I2", "value": _wire_number(data.get("I2", 0.0), 1000)},
        {"id": "I3", "value": _wire_number(data.get("I3", 0.0), 1000)},
        {"id": "P", "value": _wire_number(data.get("P", 0.0))},
        {"id": "fwdEn", "value": _wire_number(data.get("energy_import_kwh", 0.0), 10)},
        {"id": "rvsEn", "value": _wire_number(data.get("energy_export_kwh", 0.0), 10)},
        {"id": "AO1", "value": _wire_number(data.get("AO1", 0))},
        {"id": "AO2", "value": _wire_number(data.get("AO2", 0))},
        {"id": "my-PV1", "value": _wire_number(data.get("my-PV1", 0))},
        {"id": "abl1", "value": _wire_number(data.get("abl1", 0))},
        {"id": "DO1", "value": _wire_number(data.get("DO1", 0))},
        {"id": "DO2", "value": _wire_number(data.get("DO2", 0))},
        {"id": "LEDS", "value": _wire_number(data.get("LEDS", 1))},
        {"id": "LEDP", "value": _wire_number(data.get("LEDP", 2))},
        {"id": "date_time", "value": {
            "year": now.year, "month": now.month, "day": now.day,
            "hour": now.hour, "minute": now.minute, "second": now.second,
        }},
    ]
    return {"json_values": values}


def _power_item(
    value: int | float,
    text: str,
    unit: str | None = None,
    factor: float = 1,
    minimum: int | None = None,
    maximum: int | None = None,
    value_format: str | None = None,
) -> dict:
    """Build one ÖkoFEN JSON power-property entry."""
    item = {"val": value, "factor": factor, "text": text}
    if unit is not None:
        item["unit"] = unit
    if minimum is not None:
        item["min"] = minimum
    if maximum is not None:
        item["max"] = maximum
    if value_format is not None:
        item["format"] = value_format
    return item


def build_all_payload(data: dict) -> dict:
    """Build the observed ÖkoFEN-style /all power group for SmartPV polling.

    Only the power group is emitted: it is the group whose field layout was
    captured from the user's Pelletronic/VoltoPlus setup. Unsupported sources
    remain zero rather than being fabricated.
    """
    power = float(data.get("P", 0.0))
    import_w = max(0, round(-power))
    export_w = max(0, round(power))
    heater_w = max(0, round(float(data.get("power2heat_power_w", 0.0))))
    consumer_range_w = 3000
    heater_percent = min(100, round(heater_w / consumer_range_w * 100, 1))

    phase_power = []
    for phase in ("1", "2", "3"):
        voltage = float(data.get(f"U{phase}", 230.0))
        current = float(data.get(f"I{phase}", 0.0))
        # VoltoPlus uses negative phase current for feed-in.
        phase_power.append(round(voltage * current))

    fields = {
        "power_info": "powermeter data",
        "L_usage": _power_item(0, "Hausbedarf", "W", minimum=-32768, maximum=32767),
        "L_pv_total": _power_item(0, "PV Leistung", "W"),
        "L_pv_1": _power_item(0, "PV Leistung", "W"),
        "L_pv_2": _power_item(0, "PV Leistung", "W"),
        "L_from_grid": _power_item(import_w, "Netzbezug", "W", minimum=-32768, maximum=32767),
        "L_to_grid": _power_item(export_w, "Netzeinspeisung", "W", minimum=-32768, maximum=32767),
        "L_p1": _power_item(phase_power[0], "Netzbezug Phase", "W", minimum=-32768, maximum=32767),
        "L_p2": _power_item(phase_power[1], "Netzbezug Phase", "W", minimum=-32768, maximum=32767),
        "L_p3": _power_item(phase_power[2], "Netzbezug Phase", "W", minimum=-32768, maximum=32767),
        "L_batt_in": _power_item(0, "Akkuladung", "W", minimum=-32768, maximum=32767),
        "L_batt_out": _power_item(0, "Akkuentnahme", "W", minimum=-32768, maximum=32767),
        "L_batt_chg": _power_item(0, "Akku Ladestand", "%", minimum=-32768, maximum=32767),
        "L_batt_enabled": _power_item(0, "Akku Modus", value_format="0:Inaktiv|1:Aktiv"),
        "L_pwr_out_per": _power_item(heater_percent, "power2heat", "%", minimum=0, maximum=100),
        "L_pwr_out": _power_item(heater_w, "power2heat", "W", minimum=-32768, maximum=32767),
        "L_power2plug": _power_item(0, "power2plug", "W", minimum=-32768, maximum=32767),
        "L_today_total": _power_item(0, "Gesamtleistung heute", "kWh", factor=0.0001),
        "L_today_in": _power_item(0, "Netzbezug heute", "kWh", factor=0.0001),
        "L_today_out": _power_item(0, "Netzeinspeisung heute", "kWh", factor=0.0001),
        "L_powermeter_sensor": _power_item(687, "power2heat Abschalttemp.", "°C", factor=0.1, minimum=-32768, maximum=32767),
        "L_state": _power_item(
            4 if export_w else 2,
            "Status",
        ),
        "L_statetext": "Netzeinspeisung" if export_w else "Netzbezug",
        "L_total": _power_item(0, "Netzbezug"),
        "L_yesterday": _power_item(0, "Gesamtleistung gestern", "kWh", factor=0.0001),
        "L_total_tyristor": _power_item(0, "power2heat gesamt", "kWh", factor=0.0001),
        "L_yesterday_tyristor": _power_item(0, "power2heat gestern", "kWh", factor=0.0001),
        "L_total_p2p": _power_item(0, "Power2Plug total", "kWh", factor=0.0001),
        "L_yesterday_p2p": _power_item(0, "Power2Plug yesterday", "kWh", factor=0.0001),
        "L_total_pv": _power_item(0, "PV Leistung gesamt", "kWh", factor=0.0001),
        "L_yesterday_pv": _power_item(0, "PV Leistung gestern", "kWh", factor=0.0001),
        "L_today_batt_in": _power_item(0, "Battery in today"),
        "L_today_batt_out": _power_item(0, "Battery out today"),
        "L_yesterday_batt_in": _power_item(0, "Battery in yesterday"),
        "L_yesterday_batt_out": _power_item(0, "Battery out yesterday"),
        "L_output_mode": _power_item(1, "Modus", value_format="0:Aus|1:Ein"),
        "L_range": _power_item(consumer_range_w, "Verbraucherleistung", "W", minimum=500, maximum=10000),
        "L_offset": _power_item(100, "Leistungsoffset", "W", minimum=0, maximum=10000),
        "L_total_in": _power_item(0, "Netzbezug gesamt"),
        "L_total_out": _power_item(0, "Netzeinspeisung gesamt"),
        "L_yesterday_in": _power_item(0, "Netzbezug gestern", "kWh", factor=0.0001),
        "L_yesterday_out": _power_item(0, "Netzeinspeisung gestern", "kWh", factor=0.0001),
        "L_pv_own_usage": _power_item(0, "PV Eigennutzung", "%", factor=0.1),
        "offtemp": _power_item(800, "Abschalttemperatur", "°C", factor=0.1, minimum=300, maximum=900),
    }
    return {"power": fields}


class VoltoPlusHttpServer:
    """Own the local HTTP listener for the VoltoPlus API."""

    def __init__(self, hass: HomeAssistant, coordinator, bind_address: str, port: int):
        self.coordinator = coordinator
        self.bind_address = bind_address
        self.port = port
        self._runner: web.AppRunner | None = None
        self._request_history: deque[dict] = deque(maxlen=MAX_REQUEST_HISTORY)
        self._request_listeners: set[Callable[[], None]] = set()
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
        return next((item for item in self.recent_requests if item["unexpected"]), None)

    def add_request_listener(self, listener: Callable[[], None]) -> None:
        """Register a callback for new diagnostic records."""
        self._request_listeners.add(listener)

    def remove_request_listener(self, listener: Callable[[], None]) -> None:
        """Unregister a diagnostic callback."""
        self._request_listeners.discard(listener)

    async def async_start(self) -> None:
        """Start listening for incoming VoltoPlus requests."""
        app = web.Application(middlewares=[self._request_logger])
        app.router.add_get(API_VALUES_PATH, self._handle_values)
        app.router.add_get(API_ALL_PATH, self._handle_all)
        app.router.add_get(API_HEALTH_PATH, self._handle_health)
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
        _LOGGER.info("VoltoPlus API listening on http://%s:%s", self.bind_address, self.port)

    async def async_stop(self) -> None:
        """Stop the HTTP listener."""
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
            _LOGGER.info("VoltoPlus HTTP listener stopped")

    @web.middleware
    async def _request_logger(self, request: web.Request, handler) -> web.StreamResponse:
        """Record every request, its parameters and the exact response body."""
        started = time.perf_counter()
        unexpected = request.path not in KNOWN_PATHS or request.method != "GET"
        request_body = await request.read()
        request_params = {
            "query": [
                {"name": key, "value": "[REDACTED]" if _SENSITIVE_KEY.search(key) else value}
                for key, value in parse_qsl(request.query_string, keep_blank_values=True)
            ],
            "body": _decode_request_body(request_body, request.headers.get("Content-Type")),
        }
        try:
            response = await handler(request)
        except Exception:
            duration_ms = round((time.perf_counter() - started) * 1000, 1)
            self._record_request(
                request, request_params=request_params, response_body=None,
                status=500, response_bytes=0, duration_ms=duration_ms,
                unexpected=unexpected,
            )
            _LOGGER.exception("VoltoPlus HTTP request failed: %s %s", request.method, request.path)
            raise

        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        raw_response = getattr(response, "body", None)
        response_bytes = len(raw_response) if isinstance(raw_response, (bytes, bytearray)) else 0
        response_body = _decode_payload(
            bytes(raw_response) if isinstance(raw_response, (bytes, bytearray)) else b"",
            response.headers.get("Content-Type"),
        )
        self._record_request(
            request, request_params=request_params, response_body=response_body,
            status=response.status, response_bytes=response_bytes,
            duration_ms=duration_ms, unexpected=unexpected,
        )
        log = _LOGGER.warning if unexpected else _LOGGER.info
        log(
            "VoltoPlus HTTP %s %s -> %s (%s bytes, %.1f ms)%s",
            request.method, request.path, response.status, response_bytes,
            duration_ms, " [UNBEKANNT/UNERWARTET]" if unexpected else "",
        )
        return response

    def _record_request(
        self, request: web.Request, *, request_params: dict, response_body,
        status: int, response_bytes: int, duration_ms: float, unexpected: bool,
    ) -> None:
        """Store a bounded request/response record for the diagnostics sensor."""
        item = {
            "zeitstempel": datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "methode": request.method,
            "pfad": request.path,
            "parameter": request_params,
            "http_version": f"{request.version.major}.{request.version.minor}",
            "client": request.remote,
            "host": request.headers.get("Host"),
            "user_agent": request.headers.get("User-Agent", "")[:200],
            "content_type": request.headers.get("Content-Type"),
            "antwort": {
                "status": status,
                "bytes": response_bytes,
                "inhalt": response_body,
            },
            "dauer_ms": duration_ms,
            "unerwartet": unexpected,
        }
        self._request_history.append(item)
        self.request_count += 1
        if unexpected:
            self.unexpected_request_count += 1
        for listener in tuple(self._request_listeners):
            listener()

    async def _handle_values(self, request: web.Request) -> web.Response:
        """Return the VoltoPlus JSON envelope and field identifiers."""
        payload = build_values_payload(self.coordinator.data or {})
        return web.json_response(
            payload,
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
                "Access-Control-Allow-Origin": "*",
            },
        )

    async def _handle_all(self, request: web.Request) -> web.Response:
        """Return the observed ÖkoFEN-compatible power group for SmartPV."""
        payload = build_all_payload(self.coordinator.data or {})
        return web.json_response(
            payload,
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
                "Access-Control-Allow-Origin": "*",
            },
        )

    async def _handle_health(self, request: web.Request) -> web.Response:
        """Return local listener health."""
        return web.json_response({"status": "ok", "port": self.port})

    async def _handle_unknown(self, request: web.Request) -> web.Response:
        """Return 404 for undocumented paths and unsupported methods."""
        return web.json_response(
            {"error": "not_found", "path": request.path, "method": request.method},
            status=404,
        )
