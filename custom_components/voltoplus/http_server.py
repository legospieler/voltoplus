"""HTTP APIs emulating the local VoltoPlus and Fronius Solar interfaces."""

from __future__ import annotations

import json
import logging
import re
import hashlib
import time
from collections import deque
from datetime import datetime
from typing import Callable
from urllib.parse import parse_qsl

from aiohttp import web
from homeassistant.core import HomeAssistant

from .const import API_HEALTH_PATH, API_VALUES_PATH


_LOGGER = logging.getLogger(__name__)
MAX_REQUEST_HISTORY = 100
VISIBLE_REQUEST_HISTORY = 20
MAX_DIAGNOSTIC_BODY_CHARS = 16000
ALL_PATH = "/all"
FRONIUS_API_VERSION_PATH = "/solar_api/GetAPIVersion.cgi"
FRONIUS_POWER_FLOW_PATH = "/solar_api/v1/GetPowerFlowRealtimeData.fcgi"
FRONIUS_INVERTER_INFO_PATH = "/solar_api/v1/GetInverterInfo.cgi"
FRONIUS_ACTIVE_DEVICE_INFO_PATH = "/solar_api/v1/GetActiveDeviceInfo.cgi"
FRONIUS_INVERTER_REALTIME_PATH = "/solar_api/v1/GetInverterRealtimeData.cgi"
FRONIUS_METER_REALTIME_PATH = "/solar_api/v1/GetMeterRealtimeData.cgi"
FRONIUS_PATHS = {
    FRONIUS_API_VERSION_PATH,
    FRONIUS_POWER_FLOW_PATH,
    FRONIUS_INVERTER_INFO_PATH,
    FRONIUS_ACTIVE_DEVICE_INFO_PATH,
    FRONIUS_INVERTER_REALTIME_PATH,
    FRONIUS_METER_REALTIME_PATH,
}
KNOWN_PATHS = {API_VALUES_PATH, API_HEALTH_PATH, ALL_PATH, *FRONIUS_PATHS}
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


def _format_fronius_json(value, level: int = 0) -> str:
    """Format Fronius objects with non-empty braces on separate lines."""
    indent = " " * (3 * level)
    if not isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    if not value:
        return f"{indent}{{}}"

    lines = [f"{indent}{{"]
    items = list(value.items())
    for index, (key, item) in enumerate(items):
        child_indent = " " * (3 * (level + 1))
        key_text = json.dumps(str(key), ensure_ascii=False)
        is_last = index == len(items) - 1
        if isinstance(item, dict) and item:
            lines.append(f"{child_indent}{key_text} :")
            nested_lines = _format_fronius_json(item, level + 1).splitlines()
            if not is_last:
                nested_lines[-1] += ","
            lines.extend(nested_lines)
        else:
            item_text = json.dumps(item, ensure_ascii=False, separators=(",", ": "))
            suffix = "" if is_last else ","
            lines.append(f"{child_indent}{key_text} : {item_text}{suffix}")
    lines.append(f"{indent}}}")
    return "\n".join(lines)


def build_values_payload(data: dict, now: datetime | None = None) -> dict:
    """Build the complete VoltoPlus values response including per-phase power."""
    if now is None:
        # Keep the protocol module importable in its lightweight unit-test
        # environment while using Home Assistant's configured timezone at runtime.
        try:
            from homeassistant.util import dt as dt_util
        except ImportError:
            now = datetime.now().astimezone()
        else:
            now = dt_util.now()
    values = [
        {"id": "U1", "value": _wire_number(data.get("U1", 230.0), 100)},
        {"id": "U2", "value": _wire_number(data.get("U2", 230.0), 100)},
        {"id": "U3", "value": _wire_number(data.get("U3", 230.0), 100)},
        {"id": "I1", "value": _wire_number(data.get("I1", 0.0), 1000)},
        {"id": "I2", "value": _wire_number(data.get("I2", 0.0), 1000)},
        {"id": "I3", "value": _wire_number(data.get("I3", 0.0), 1000)},
        {"id": "P", "value": _wire_number(data.get("P", 0.0))},
        {"id": "p1", "value": _wire_number(data.get("p1", data.get("P", 0.0) / 3.0))},
        {"id": "p2", "value": _wire_number(data.get("p2", data.get("P", 0.0) / 3.0))},
        {"id": "p3", "value": _wire_number(data.get("p3", data.get("P", 0.0) / 3.0))},
        {"id": "fwdEn", "value": _wire_number(data.get("fwdEn", 3358))},
        {"id": "rvsEn", "value": _wire_number(data.get("rvsEn", 541))},
        {"id": "AO1", "value": _wire_number(data.get("AO1", 0))},
        {"id": "AO2", "value": _wire_number(data.get("AO2", 0))},
        {"id": "my-PV1", "value": _wire_number(data.get("my-PV1", 0))},
        {"id": "abl1", "value": _wire_number(data.get("abl1", 0))},
        {"id": "DO1", "value": _wire_number(data.get("DO1", 0))},
        {"id": "DO2", "value": _wire_number(data.get("DO2", 0))},
        {"id": "LEDS", "value": _wire_number(data.get("LEDS", 1))},
        {"id": "LEDP", "value": _wire_number(data.get("LEDP", 2))},
        {
            "id": "date_time",
            "value": {
                "year": now.year,
                "month": now.month,
                "day": now.day,
                "hour": now.hour,
                "minute": now.minute,
                "second": now.second,
            },
        },
    ]
    return {"json_values": values}


def _fronius_head(request: web.Request, now: datetime) -> dict:
    """Build the common Fronius Solar API response header."""
    return {
        "RequestArguments": dict(request.query),
        "Status": {"Code": 0, "Reason": "", "UserMessage": ""},
        "Timestamp": now.isoformat(timespec="seconds"),
    }


def build_fronius_power_flow(data: dict, request: web.Request, now: datetime | None = None) -> dict:
    """Build a Fronius Solar API V1.13-shaped response without battery storage.

    VoltoPlus P is positive for feed-in; Fronius P_Grid is positive for import.
    A synthetic 500 W household load is modelled while exporting. During import,
    the grid supplies the full load. PV, load and grid therefore balance.
    """
    now = now or datetime.now().astimezone()
    grid_power_w = round(-float(data.get("P", 0.0)), 1)
    load_power_w = round(
        float(data.get("fronius_load_power_w", 500.0 if grid_power_w < 0 else max(0.0, grid_power_w))),
        1,
    )
    pv_power_w = round(
        float(data.get("fronius_pv_power_w", max(0.0, load_power_w - grid_power_w))),
        1,
    )

    # Fronius uses negative P_Load for consumption and positive P_PV for
    # production. These values satisfy P_Grid = -P_PV - P_Load.
    load_signed_w = -load_power_w
    pv_consumed_w = min(pv_power_w, load_power_w)
    autonomy = round(100.0 * pv_consumed_w / load_power_w, 2) if load_power_w else 0.0
    self_consumption = (
        round(100.0 * pv_consumed_w / pv_power_w, 2) if pv_power_w else None
    )

    energy_day_wh = round(float(data.get("fronius_energy_day_wh", 1850.0)), 1)
    energy_year_wh = round(float(data.get("fronius_energy_year_wh", 1_250_000.0)), 1)
    energy_total_wh = round(float(data.get("fronius_energy_total_wh", 6_850_000.0)), 1)

    return {
        "Body": {
            "Data": {
                "Inverters": {
                    "1": {
                        "DT": 1,
                        "E_Day": None,
                        "E_Total": energy_total_wh,
                        "E_Year": None,
                        "P": int(round(pv_power_w)),
                    }
                },
                "SecondaryMeters": {},
                "Site": {
                    "BackupMode": False,
                    "E_Day": None,
                    "E_Total": energy_total_wh,
                    "E_Year": None,
                    "Meter_Location": "grid",
                    "Mode": "bidirectional",
                    "P_Grid": grid_power_w,
                    "P_Load": load_signed_w,
                    "P_PV": pv_power_w,
                    "rel_Autonomy": autonomy,
                    "rel_SelfConsumption": self_consumption,
                },
                "Smartloads": {
                    "OhmpilotEcos": {},
                    "Ohmpilots": {},
                },
                "Version": "13",
            }
        },
        "Head": _fronius_head(request, now),
    }

def build_fronius_inverter_info(request: web.Request, now: datetime | None = None) -> dict:
    """Build the Fronius inverter discovery response.

    The simulator has no configured Fronius inverter identity, serial number or
    model type. Returning an empty Data object is preferable to fabricating one.
    """
    now = now or datetime.now().astimezone()
    return {
        "Body": {"Data": {}},
        "Head": _fronius_head(request, now),
    }


def build_fronius_active_device_info(
    request: web.Request, now: datetime | None = None
) -> dict:
    """Advertise the virtual inverter consistently as Fronius device 1."""
    now = now or datetime.now().astimezone()
    device_class = request.query.get("DeviceClass", "System")
    inverter = {"1": {"DT": 1}}
    if device_class == "System":
        data = {
            "Inverter": inverter,
            "Meter": {"0": {"DT": -1, "Serial": "00000000"}},
            "Ohmpilot": {},
            "Storage": {"0": {"DT": -1}},
        }
    elif device_class == "Inverter":
        data = inverter
    else:
        data = {}
    return {
        "Body": {"Data": data},
        "Head": _fronius_head(request, now),
    }


def _fronius_value(value: float | int | None, unit: str) -> dict:
    """Return one Fronius value/unit pair, preserving unavailable values as null."""
    return {"Value": round(value, 2) if value is not None else None, "Unit": unit}


def build_fronius_inverter_realtime(
    data: dict, request: web.Request, now: datetime | None = None
) -> dict:
    """Build CommonInverterData matching the observed single-phase Fronius inverter."""
    now = now or datetime.now().astimezone()
    pv_power_w = max(
        0.0,
        float(data.get("fronius_pv_power_w", max(0.0, 500.0 + float(data.get("P", 0.0))))),
    )

    # The observed inverter is single-phase (approximately 230 V AC).
    ac_voltage_v = 230.0
    power_factor = 0.99
    apparent_power_va = pv_power_w / power_factor
    ac_current_a = apparent_power_va / ac_voltage_v

    # Two synthetic MPPT inputs. Their combined DC power tracks PAC.
    dc_voltage_1_v = 300.0
    dc_voltage_2_v = 620.0
    dc_current_1_a = (pv_power_w / 2.0) / dc_voltage_1_v
    dc_current_2_a = (pv_power_w / 2.0) / dc_voltage_2_v
    total_energy_wh = max(0.0, float(data.get("fronius_energy_total_wh", 0.0)))

    payload = {
        "Body": {
            "Data": {
                "DAY_ENERGY": _fronius_value(None, "Wh"),
                "DeviceStatus": {
                    "ErrorCode": 0,
                    "InverterState": "Running",
                    "StatusCode": 7,
                },
                "FAC": _fronius_value(50.0, "Hz"),
                "IAC": _fronius_value(ac_current_a, "A"),
                "IDC": _fronius_value(dc_current_1_a, "A"),
                "IDC_2": _fronius_value(dc_current_2_a, "A"),
                "IDC_3": _fronius_value(None, "A"),
                "IDC_4": _fronius_value(None, "A"),
                "PAC": _fronius_value(pv_power_w, "W"),
                "SAC": _fronius_value(apparent_power_va, "VA"),
                "TOTAL_ENERGY": _fronius_value(total_energy_wh, "Wh"),
                "UAC": _fronius_value(ac_voltage_v, "V"),
                "UDC": _fronius_value(dc_voltage_1_v, "V"),
                "UDC_2": _fronius_value(dc_voltage_2_v, "V"),
                "UDC_3": _fronius_value(None, "V"),
                "UDC_4": _fronius_value(None, "V"),
                "YEAR_ENERGY": _fronius_value(None, "Wh"),
            }
        },
        "Head": _fronius_head(request, now),
    }
    payload["Head"]["RequestArguments"].setdefault("DeviceClass", "Inverter")
    return payload


def build_fronius_meter_realtime(
    data: dict, request: web.Request, now: datetime | None = None
) -> dict:
    """Build a Fronius Smart Meter response for the primary grid connection.

    Meter 0 is located at the grid interconnection point (location 0). Thus
    positive active power means grid import and negative active power means
    feed-in. VoltoPlus uses the opposite sign for P (positive feed-in).
    """
    now = now or datetime.now().astimezone()
    scope = request.query.get("Scope", "System")
    device_id = request.query.get("DeviceId", "0")

    if scope not in {"System", "Device"}:
        meter_data = {}
    elif scope == "Device" and device_id != "0":
        meter_data = {}
    else:
        # Keep the Fronius grid meter consistent with the existing VoltoPlus
        # and Fronius power-flow sign conventions.
        grid_power_w = -float(data.get("P", 0.0))
        phase_grid_power = [
            -float(data.get(f"p{phase}", data.get("P", 0.0) / 3.0))
            for phase in (1, 2, 3)
        ]
        # Avoid small rounding drift between the phase channels and the sum.
        phase_grid_power[2] += grid_power_w - sum(phase_grid_power)

        voltages = [
            max(1.0, float(data.get(f"U{phase}", 230.0)))
            for phase in (1, 2, 3)
        ]
        phase_currents = [
            abs(power) / voltage
            for power, voltage in zip(phase_grid_power, voltages)
        ]
        phase_apparent = [abs(power) for power in phase_grid_power]
        phase_factors = [
            0.0 if power == 0 else (1.0 if power > 0 else -1.0)
            for power in phase_grid_power
        ]

        # These are the simulator's existing monotonically increasing
        # VoltoPlus energy counters, converted from kWh to Fronius Wh.
        imported_wh = max(0.0, float(data.get("energy_import_kwh", 0.0)) * 1000.0)
        exported_wh = max(0.0, float(data.get("energy_export_kwh", 0.0)) * 1000.0)
        phase_import_wh = imported_wh / 3.0
        phase_export_wh = exported_wh / 3.0

        meter_data = {
            "Current_AC_Phase_1": round(phase_currents[0], 3),
            "Current_AC_Phase_2": round(phase_currents[1], 3),
            "Current_AC_Phase_3": round(phase_currents[2], 3),
            "Current_AC_Sum": round(sum(phase_currents), 3),
            "Details": {
                "Manufacturer": "Fronius",
                "Model": "Smart_Meter_63A",
            },
            "Enable": 1,
            "EnergyReactive_VArAC_Sum_Consumed": 0.0,
            "EnergyReactive_VArAC_Sum_Produced": 0.0,
            "EnergyReal_WAC_Minus_Absolute": round(exported_wh, 1),
            "EnergyReal_WAC_Plus_Absolute": round(imported_wh, 1),
            "EnergyReal_WAC_Phase_1_Consumed": round(phase_import_wh, 1),
            "EnergyReal_WAC_Phase_1_Produced": round(phase_export_wh, 1),
            "EnergyReal_WAC_Phase_2_Consumed": round(phase_import_wh, 1),
            "EnergyReal_WAC_Phase_2_Produced": round(phase_export_wh, 1),
            "EnergyReal_WAC_Phase_3_Consumed": round(phase_import_wh, 1),
            "EnergyReal_WAC_Phase_3_Produced": round(phase_export_wh, 1),
            "EnergyReal_WAC_Sum_Consumed": round(imported_wh, 1),
            "EnergyReal_WAC_Sum_Produced": round(exported_wh, 1),
            "Frequency_Phase_Average": 50.0,
            "Meter_Location_Current": 0,
            "PowerApparent_S_Phase_1": round(phase_apparent[0], 1),
            "PowerApparent_S_Phase_2": round(phase_apparent[1], 1),
            "PowerApparent_S_Phase_3": round(phase_apparent[2], 1),
            "PowerApparent_S_Sum": round(sum(phase_apparent), 1),
            "PowerFactor_Phase_1": round(phase_factors[0], 3),
            "PowerFactor_Phase_2": round(phase_factors[1], 3),
            "PowerFactor_Phase_3": round(phase_factors[2], 3),
            "PowerFactor_Sum": (
                round(grid_power_w / sum(phase_apparent), 3)
                if sum(phase_apparent) else 0.0
            ),
            "PowerReactive_Q_Phase_1": 0.0,
            "PowerReactive_Q_Phase_2": 0.0,
            "PowerReactive_Q_Phase_3": 0.0,
            "PowerReactive_Q_Sum": 0.0,
            "PowerReal_P_Phase_1": round(phase_grid_power[0], 1),
            "PowerReal_P_Phase_2": round(phase_grid_power[1], 1),
            "PowerReal_P_Phase_3": round(phase_grid_power[2], 1),
            "PowerReal_P_Sum": round(grid_power_w, 1),
            "TimeStamp": int(now.timestamp()),
            "Visible": 1,
            "Voltage_AC_PhaseToPhase_12": round(
                (voltages[0] ** 2 + voltages[1] ** 2 + voltages[0] * voltages[1]) ** 0.5, 1
            ),
            "Voltage_AC_PhaseToPhase_23": round(
                (voltages[1] ** 2 + voltages[2] ** 2 + voltages[1] * voltages[2]) ** 0.5, 1
            ),
            "Voltage_AC_PhaseToPhase_31": round(
                (voltages[2] ** 2 + voltages[0] ** 2 + voltages[2] * voltages[0]) ** 0.5, 1
            ),
            "Voltage_AC_Phase_1": round(voltages[0], 1),
            "Voltage_AC_Phase_2": round(voltages[1], 1),
            "Voltage_AC_Phase_3": round(voltages[2], 1),
        }

    if scope == "System":
        response_data = {"0": meter_data} if meter_data else {}
    else:
        response_data = meter_data

    payload = {
        "Body": {"Data": response_data},
        "Head": _fronius_head(request, now),
    }
    payload["Head"]["RequestArguments"].setdefault("DeviceClass", "Meter")
    return payload


class VoltoPlusHttpServer:
    """Own the local HTTP listener for the VoltoPlus and Fronius APIs."""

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
        """Start listening for incoming VoltoPlus and Fronius requests."""
        app = web.Application(middlewares=[self._request_logger])
        app.router.add_get(API_VALUES_PATH, self._handle_values)
        app.router.add_get(ALL_PATH, self._handle_all_not_found)
        app.router.add_get(API_HEALTH_PATH, self._handle_health)
        app.router.add_get(FRONIUS_API_VERSION_PATH, self._handle_fronius_api_version)
        app.router.add_get(FRONIUS_POWER_FLOW_PATH, self._handle_fronius_power_flow)
        app.router.add_get(FRONIUS_INVERTER_INFO_PATH, self._handle_fronius_inverter_info)
        app.router.add_get(FRONIUS_ACTIVE_DEVICE_INFO_PATH, self._handle_fronius_active_device_info)
        app.router.add_get(FRONIUS_INVERTER_REALTIME_PATH, self._handle_fronius_inverter_realtime)
        app.router.add_get(FRONIUS_METER_REALTIME_PATH, self._handle_fronius_meter_realtime)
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
        _LOGGER.info("VoltoPlus/Fronius API listening on http://%s:%s", self.bind_address, self.port)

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
                {
                    "name": key,
                    "value": "[REDACTED]" if _SENSITIVE_KEY.search(key) else value,
                }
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
                status=500, response_bytes=0,
                response_body_sha256=hashlib.sha256(b"").hexdigest(),
                response_headers={}, duration_ms=duration_ms,
                unexpected=unexpected,
            )
            _LOGGER.exception("VoltoPlus HTTP request failed: %s %s", request.method, request.path)
            raise

        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        raw_response = getattr(response, "body", None)
        response_body_bytes = (
            bytes(raw_response)
            if isinstance(raw_response, (bytes, bytearray))
            else b""
        )
        response_bytes = len(response_body_bytes)
        response_body = _decode_payload(
            response_body_bytes,
            response.headers.get("Content-Type"),
        )
        self._record_request(
            request, request_params=request_params, response_body=response_body,
            status=response.status, response_bytes=response_bytes,
            response_body_sha256=hashlib.sha256(response_body_bytes).hexdigest(),
            response_headers={
                key: value[:500]
                for key, value in response.headers.items()
                if not _SENSITIVE_KEY.search(key)
            },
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
        status: int, response_bytes: int, response_body_sha256: str,
        response_headers: dict, duration_ms: float, unexpected: bool,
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
            "request_headers": {
                key: value[:500]
                for key, value in request.headers.items()
                if not _SENSITIVE_KEY.search(key)
            },
            "content_type": request.headers.get("Content-Type"),
            "antwort": {
                "status": status,
                "http_version": f"{request.version.major}.{request.version.minor}",
                "headers": dict(response_headers),
                "bytes": response_bytes,
                "sha256": response_body_sha256,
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

    def _json_response(self, payload: dict, *, indent: int | None = None) -> web.Response:
        """Serialize a JSON response with local API headers."""
        serialized = (
            _format_fronius_json(payload)
            if indent == 3
            else json.dumps(
                payload,
                ensure_ascii=False,
                indent=indent,
                separators=None if indent is not None else (",", ":"),
            )
        )
        body = serialized.encode("utf-8")
        return web.Response(
            body=body,
            content_type="application/json",
            charset="utf-8",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
                "Access-Control-Allow-Origin": "*",
            },
        )

    async def _handle_values(self, request: web.Request) -> web.Response:
        """Return compact VoltoPlus JSON for both supported values paths."""
        return self._json_response(build_values_payload(self.coordinator.data or {}))

    async def _handle_fronius_api_version(self, request: web.Request) -> web.Response:
        """Return Fronius Solar API version discovery information."""
        return self._json_response({
            "APIVersion": 1,
            "BaseURL": "/solar_api/v1/",
            "CompatibilityRange": "1.5-9",
        })

    async def _handle_fronius_power_flow(self, request: web.Request) -> web.Response:
        """Return Fronius system grid power using the available simulator power."""
        return self._json_response(
            build_fronius_power_flow(self.coordinator.data or {}, request),
            indent=3,
        )

    async def _handle_fronius_inverter_info(self, request: web.Request) -> web.Response:
        """Return Fronius inverter discovery information."""
        return self._json_response(build_fronius_inverter_info(request))

    async def _handle_fronius_active_device_info(self, request: web.Request) -> web.Response:
        """Return Fronius active-device discovery information."""
        return self._json_response(build_fronius_active_device_info(request))

    async def _handle_fronius_inverter_realtime(self, request: web.Request) -> web.Response:
        """Return CommonInverterData for the virtual Fronius inverter."""
        return self._json_response(
            build_fronius_inverter_realtime(self.coordinator.data or {}, request),
            indent=3,
        )

    async def _handle_fronius_meter_realtime(self, request: web.Request) -> web.Response:
        """Return Smart Meter 0 data for System or Device scope requests."""
        return self._json_response(
            build_fronius_meter_realtime(self.coordinator.data or {}, request),
            indent=3,
        )

    async def _handle_health(self, request: web.Request) -> web.Response:
        """Return local listener health."""
        return web.json_response({"status": "ok", "port": self.port})

    async def _handle_all_not_found(self, request: web.Request) -> web.Response:
        """Return the Nginx-style 404 response for the legacy /all endpoint."""
        return self._nginx_not_found(request)

    async def _handle_unknown(self, request: web.Request) -> web.Response:
        """Return the Nginx-style HTML 404 page for unknown requests."""
        return self._nginx_not_found(request)

    def _nginx_not_found(self, request: web.Request) -> web.Response:
        """Build a plain Nginx-style 404 page."""
        body = (
            "<html>\r\n"
            "<head><title>404 Not Found</title></head>\r\n"
            "<body>\r\n"
            "<center><h1>404 Not Found</h1></center>\r\n"
            "<hr><center>nginx</center>\r\n"
            "</body>\r\n"
            "</html>\r\n"
        )
        return web.Response(
            text=body,
            status=404,
            content_type="text/html",
            charset="utf-8",
            headers={"Server": "nginx"},
        )
