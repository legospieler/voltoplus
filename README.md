# VoltoPlus Simulator for Home Assistant

A Home Assistant custom integration that emulates the local HTTP values interface of a my-PV VoltoPlus for SmartPV/Pelletronic integration testing.

> **Protocol status:** `GET /api/v1/values` is based on observed VoltoPlus devices. An experimental `GET /all` endpoint has been added for the ÖkoFEN SmartPV polling observed on the user's network. It returns the observed `power` group only; acceptance by the Pelletronic and the remaining optional groups have not yet been verified.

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
- `GET /api/v1/values` returns the VoltoPlus `json_values` array with the observed field IDs and wire types.
- Experimental `GET /all` returns the observed ÖkoFEN JSON `power` group used for SmartPV measurements. Unsupported PV, battery and energy-counter sources currently return zero; `L_pwr_out` uses the configured ÖkoFEN Power2Heat feedback entity when available.
- `GET /health` is a simulator-only health check; it is not presented as a native VoltoPlus endpoint.
- No-cache response headers and permissive CORS header matching observed device responses.
- Records every incoming request with timestamp, method, path, query/body parameters, response status and response body.
- The `sensor.voltoplus_http_requests` diagnostic sensor updates immediately and exposes the latest 20 records; up to 100 are kept in memory.
- A passive Modbus TCP diagnostic listener also listens on port 502. `sensor.voltoplus_modbus_requests` shows connection attempts and received MBAP/PDU frames, including client IP, function code and register addresses. It deliberately sends no Modbus responses and does not change any registers. If port 502 cannot be bound, HTTP operation continues and the error is shown on the diagnostic sensor.
- Sensitive parameter keys (tokens, passwords, authorization, cookies and API keys) are redacted; diagnostic bodies are capped at 16,000 characters.
- Unknown paths and unsupported methods are recorded as warnings and receive JSON 404 responses.
- EVCC-compatible ampere-based heating current target and optional Home Assistant enable controls.
- Balanced three-phase measurements are derived from the requested power and configured ÖkoFEN offset.

## Local API compatibility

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
    {"id": "P", "value": "2500"},
    {"id": "fwdEn", "value": "0"},
    {"id": "rvsEn", "value": "0"},
    {"id": "AO1", "value": "0"},
    {"id": "AO2", "value": "0"},
    {"id": "my-PV1", "value": "0"},
    {"id": "abl1", "value": "0"},
    {"id": "DO1", "value": "0"},
    {"id": "DO2", "value": "0"},
    {"id": "LEDS", "value": "1"},
    {"id": "LEDP", "value": "2"},
    {"id": "date_time", "value": {
      "year": 2026, "month": 12, "day": 19,
      "hour": 12, "minute": 0, "second": 0
    }}
  ]
}
```

Wire scaling used by the simulator:
- Voltage U1–U3: volts × 100 (for example 230.00 V → `"23000"`).
- Current I1–I3: amperes × 1000 (for example 3.623 A → `"3623"`).
- Active power P: integer watts as a string.
- Energy fwdEn/rvsEn: 0.1-kWh counter ticks (kWh × 10).
- Scalar `value` fields are strings; `date_time.value` is an object, as on the observed device.

The simulator currently mirrors the field set observed on the user's VoltoPlus firmware. Some older public captures also contain per-phase active power fields `P1`, `P2`, and `P3`; they are not emitted by default because they were absent from the reference device response used for this implementation.

## Experimental ÖkoFEN `/all` endpoint

The Pelletronic at `192.168.128.196` was observed requesting `GET /all` from the simulator. The simulator now answers with a JSON object containing the captured `power` group and the field metadata (`val`, `unit`, `factor`, limits, formats and text). Grid import/export and phase powers are derived from the simulator's existing `P` and `U1–U3` / `I1–I3` measurements. Power2Heat output is read from the configured feedback entity. PV production, battery measurements and energy counters have no source in the current simulator and are therefore reported as zero. The endpoint intentionally does not invent the other ÖkoFEN groups (`system`, `hk1`, etc.).

This is a protocol experiment, not yet proof of full SmartPV compatibility. After installing it, inspect `sensor.voltoplus_http_requests` for `GET /all` with HTTP 200 and check whether the Pelletronic starts making further requests or updates its SmartPV display.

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
