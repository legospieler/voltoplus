# VoltoPlus Simulator for Home Assistant

A Home Assistant custom integration that emulates the local HTTP values interface of a my-PV VoltoPlus for SmartPV/Pelletronic integration testing. It also exposes a first, read-only compatibility layer for the Fronius Solar API.

> **Protocol status:** `GET /api/v1/values` is based on observed VoltoPlus devices. `GET /all` is provided as a compatibility alias and returns the same JSON payload. The exact original firmware response on `/all` has not been verified. Fronius requests are implemented from the published Solar API V1 response structures; they have not yet been confirmed as requests made by ÖkoFEN.

## EVCC heating device

The integration exposes the EVCC heater target as a current in amperes, matching the required `setMaxCurrent` field of EVCC's `template:homeassistant` charger.

Relevant entities:

- `number.voltoplus_heater_max_current`: requested three-phase heater current in A (0–13 A, 0.1 A steps).
- `sensor.voltoplus_active_power`: calculated VoltoPlus active power in W.
- `sensor.voltoplus_status`: `B` in standby, `C` while the selected ÖkoFEN Power2Heat feedback reports positive output.
- `switch.voltoplus_heater_enable` and `binary_sensor.voltoplus_heater_enabled`: optional manual enable/disable control in Home Assistant.

In EVCC's per-charger `template:homeassistant` configuration, set:

```yaml
setMaxCurrent: number.voltoplus_heater_max_current
```

The current target is converted internally to three-phase power using 230 V per phase (690 W per ampere). For a positive target, the configured ÖkoFEN household-surplus offset is added to the resulting power. The offset is ignored at 0 A, so it cannot turn the heater on by itself. The phase currents exposed to the VoltoPlus API are calculated from the resulting power and remain negative to represent feed-in. The old watt-based target entity is removed.

## Features

- Embedded HTTP server, default listener `0.0.0.0:80`.
- `GET /api/v1/values` returns a minimal VoltoPlus `json_values` array containing only U1–U3, I1–I3 and P.
- `GET /all` and `GET /api/v1/values` use the same handler, payload builder and live coordinator data. Both return compact single-line JSON (no pretty-print linefeeds); HTTP `Content-Length` is calculated from the encoded response bytes.
- Read-only Fronius Solar API V1 compatibility endpoints for API version discovery, PowerFlow, inverter info and active-device info.
- `GET /health` is a simulator-only health check; it is not presented as a native VoltoPlus endpoint.
- No-cache response headers and permissive CORS header matching observed device responses.
- Records every incoming request with timestamp, method, path, query/body parameters, response status and response body.
- The `sensor.voltoplus_http_requests` diagnostic sensor updates immediately and exposes the latest 20 records; up to 100 are kept in memory.
- A passive Modbus TCP diagnostic listener also listens on port 502. `sensor.voltoplus_modbus_requests` shows connection attempts and received MBAP/PDU frames, including client IP, function code and register addresses. It deliberately sends no Modbus responses and does not change any registers. If port 502 cannot be bound, HTTP operation continues and the error is shown on the diagnostic sensor.
- Sensitive parameter keys (tokens, passwords, authorization, cookies and API keys) are redacted; diagnostic bodies are capped at 16,000 characters.
- Unknown paths and unsupported methods are recorded as warnings and receive an Apache-style HTML 404 response. Supported API paths are not treated as unexpected requests.
- EVCC-compatible ampere-based heating current target and optional Home Assistant enable controls.
- Balanced three-phase measurements are derived from the requested power and configured ÖkoFEN offset.

## Local VoltoPlus API compatibility

The response follows the observed structure:

```json
{
  "json_values": [
    {"id": "U1", "value": "23000"},
    {"id": "U2", "value": "23000"},
    {"id": "U3", "value": "23000"},
    {"id": "I1", "value": "-3623"},
    {"id": "I2", "value": "-3623"},
    {"id": "I3", "value": "-3623"},
    {"id": "P", "value": "2500"}
  ]
}
```

Wire scaling used by the simulator:
- Voltage U1–U3: volts × 100 (for example 230.00 V → `"23000"`).
- Current I1–I3: amperes × 1000 (for example 3.623 A → `"3623"`).
- Active power P: integer watts as a string.
- All seven `value` fields are strings, matching the observed VoltoPlus wire format.

For this compatibility test, all additional fields are deliberately omitted. The response contains only the three phase voltages, three phase currents and total active power.

## Fronius Solar API V1 compatibility

The following read-only routes are available on the same HTTP listener:

| Request | Purpose |
| --- | --- |
| `GET /solar_api/GetAPIVersion.cgi` | Returns API version 1 and base path `/solar_api/v1/`. |
| `GET /solar_api/v1/GetPowerFlowRealtimeData.fcgi` | Returns the current grid power in `Body.Data.Site.P_Grid`. |
| `GET /solar_api/v1/GetInverterInfo.cgi` | Returns a valid response envelope with an empty `Body.Data` collection. |
| `GET /solar_api/v1/GetActiveDeviceInfo.cgi?DeviceClass=System` | Returns the system discovery envelope with empty Inverter and Meter collections. |

The PowerFlow mapping uses the simulator's existing `P` value only: the VoltoPlus simulator convention is positive for feed-in, while Fronius `P_Grid` is positive for grid import. The value is therefore sign-inverted (`P_Grid = -P`). The implementation deliberately does not fabricate PV production, household load, battery power, energy counters, inverter model/type, serial numbers or device IDs. Those fields/identities are not currently provided by the configured Home Assistant entities. Consequently, the discovery endpoints are protocol-shaped stubs and do not claim that a real Fronius inverter or meter has been identified.

The Fronius endpoints are additive and do not change the existing VoltoPlus response. All requests, including Fronius requests and query parameters such as `DeviceClass`, appear in `sensor.voltoplus_http_requests`. No Fronius write/control endpoints are exposed.

## ÖkoFEN `/all` endpoint

The Pelletronic was observed requesting `GET /all`. This path now returns HTTP 200 with the same compact `json_values` JSON response, live coordinator data and headers as `GET /api/v1/values`. Both paths use the same handler and payload builder. Requests to `/all` are recorded as expected requests, not as unexpected 404s.

## Protocol regression tests

Run the protocol tests locally with:

```bash
python -m pip install pytest aiohttp
python -m pytest -q
```

The GitHub Actions workflow `Protocol tests` runs the same suite on pushes and pull requests. The current golden tests check the VoltoPlus wire fields and scaling, Fronius PowerFlow sign conversion and discovery response shapes, and Modbus request decoding.

**Victron status:** the Modbus TCP listener is still diagnostic-only. The Victron test deliberately verifies that a Unit-ID 100 read request for registers 820–822 is decoded and logged but receives no response. This is a regression test for the current state, not a passing Victron API compatibility test. A real Victron comparison becomes possible only after the Modbus register-response implementation is added.

## Installation

### HACS / Home Assistant Marketplace

Add `legospieler/voltoplus` as a custom repository in HACS / Marketplace, select **Integration**, install **VoltoPlus Simulator**, restart Home Assistant, then add it under Settings → Devices & services → Add integration.

### Manual installation

Copy `custom_components/voltoplus` into `<HA config>/custom_components/voltoplus/`, restart Home Assistant, then add the integration.

## Network / port

For Home Assistant running with Docker `network_mode: host`, no Docker ports mapping is required. TCP ports 80 (HTTP) and 502 (passive Modbus diagnostics) must be available. The Modbus listener is diagnostic-only and sends no replies. Use `0.0.0.0` to accept LAN connections. Do not expose this unauthenticated simulator to the public internet.

## HTTP and Modbus diagnostics

Inspect `sensor.voltoplus_http_requests` in Developer Tools → States. Its attributes contain the last 20 HTTP transactions, including local timestamp, method, path, query/body parameters, response status and response content. The sensor updates as soon as a request arrives. The integration keeps at most 100 records in memory; history is cleared when the integration reloads or Home Assistant restarts. Sensitive fields are redacted and large bodies are truncated. This shows the full response sent to the Pelletronic, but cannot reveal which individual fields the Pelletronic chooses to parse. The separate `sensor.voltoplus_modbus_requests` shows whether clients connect to TCP port 502 and, if they send Modbus TCP frames, their function codes and register addresses. No Modbus response is sent, so a client may time out; this listener is intended only to identify the protocol being attempted.

## Power convention

- Positive P represents the configured export/feed-in convention used by the VoltoPlus simulator.
- Negative P represents the configured grid-import convention.
- Phase currents are negative to represent feed-in, independently of the positive active-power value P.
- For an active heater target, the three phase currents are balanced and calculated from the resulting power at nominal 230 V per phase: I1 = I2 = I3 = -P / (3 × 230 V).
- A zero-watt heater target produces zero power and zero phase currents; the configured household-surplus offset is ignored.

## License

AGPL-3.0-only
