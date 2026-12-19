# VoltoPlus Simulator for Home Assistant

A Home Assistant custom integration that emulates the local HTTP values interface of a my-PV VoltoPlus for SmartPV/Pelletronic integration testing.

> **Protocol status:** The response envelope and fields are based on observed VoltoPlus devices. The only local measurement endpoint currently confirmed by the available device examples is `GET /api/v1/values`. Unknown requests are logged so additional firmware-specific endpoints can be identified from real traffic rather than guessed.

## EVCC heating device

The integration exposes a watt-based target for EVCC. Use EVCC's `type: heatpump` device, not the Home Assistant wallbox template: the wallbox template writes amperes, while the heatpump device accepts a direct heating-power target in watts.

Relevant entities:

- `number.voltoplus_heater_target_power`: requested heating power in W.
- `sensor.voltoplus_active_power`: calculated VoltoPlus active power in W.
- `sensor.voltoplus_status`: `B` in standby, `C` while the selected ÖkoFEN Power2Heat feedback reports positive output.
- `switch.voltoplus_heater_enable` and `binary_sensor.voltoplus_heater_enabled`: optional manual enable/disable control in Home Assistant.

Example EVCC configuration (replace the host, token and entity IDs if HA assigned different ones):

```yaml
chargers:
  - name: oekofen_heizstab
    type: heatpump

    # Read actual heating power from ÖkoFEN feedback (W)
    power:
      source: http
      uri: http://homeassistant.local:8123/api/states/sensor.keller_pellematic_smart_pv_power2heat_pwr_out
      auth:
        type: bearer
        token: HOME_ASSISTANT_LONG_LIVED_ACCESS_TOKEN
      jq: .state | tonumber
      timeout: 10s

    # Write EVCC's power target directly in W to the HA number entity
    setmaxpower:
      source: http
      uri: http://homeassistant.local:8123/api/services/number/set_value
      method: POST
      auth:
        type: bearer
        token: HOME_ASSISTANT_LONG_LIVED_ACCESS_TOKEN
      headers:
        - content-type: application/json
      body: '{"entity_id":"number.voltoplus_heater_target_power","value":${setmaxpower:%d}}'

    # Optional: read back the requested maximum power
    getmaxpower:
      source: http
      uri: http://homeassistant.local:8123/api/states/number.voltoplus_heater_target_power
      auth:
        type: bearer
        token: HOME_ASSISTANT_LONG_LIVED_ACCESS_TOKEN
      jq: .state | tonumber
      timeout: 10s
```

EVCC sends the target in watts; no ampere conversion is performed by the integration. A target of 0 W means off. For positive targets, the configured ÖkoFEN household-surplus offset is added by the coordinator. The offset is ignored at 0 W, so it cannot turn the heater on by itself. The phase currents exposed to the VoltoPlus API are calculated from the resulting power at nominal 230 V per phase and remain negative to represent feed-in.

The Home Assistant bearer token is a long-lived access token created by a dedicated HA user. Keep it private and do not commit a real token to the repository.

## Features

- Embedded HTTP server, default listener `0.0.0.0:80`.
- `GET /api/v1/values` returns the VoltoPlus `json_values` array with the observed field IDs and wire types.
- `GET /health` is a simulator-only health check; it is not presented as a native VoltoPlus endpoint.
- No-cache response headers and permissive CORS header matching observed device responses.
- Records every incoming request with timestamp, method, path, query/body parameters, response status and response body.
- The `sensor.voltoplus_http_requests` diagnostic sensor updates immediately and exposes the latest 20 records; up to 100 are kept in memory.
- Sensitive parameter keys (tokens, passwords, authorization, cookies and API keys) are redacted; diagnostic bodies are capped at 16,000 characters.
- Unknown paths and unsupported methods are recorded as warnings and receive JSON 404 responses.
- EVCC-compatible watt-based heating power target and optional Home Assistant enable controls.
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

## Installation

### HACS / Home Assistant Marketplace

Add `legospieler/voltoplus` as a custom repository in HACS / Marketplace, select **Integration**, install **VoltoPlus Simulator**, restart Home Assistant, then add it under Settings → Devices & services → Add integration.

### Manual installation

Copy `custom_components/voltoplus` into `<HA config>/custom_components/voltoplus/`, restart Home Assistant, then add the integration.

## Network / port

For Home Assistant running with Docker `network_mode: host`, no Docker ports mapping is required. TCP port 80 must be free. Use `0.0.0.0` to accept LAN connections. Do not expose this unauthenticated simulator to the public internet.

## HTTP diagnostics

Inspect `sensor.voltoplus_http_requests` in Developer Tools → States. Its attributes contain the last 20 HTTP transactions, including local timestamp, method, path, query/body parameters, response status and response content. The sensor updates as soon as a request arrives. The integration keeps at most 100 records in memory; history is cleared when the integration reloads or Home Assistant restarts. Sensitive fields are redacted and large bodies are truncated. This shows the full response sent to the Pelletronic, but cannot reveal which individual fields the Pelletronic chooses to parse.

## Power convention

- Positive P represents the configured export/feed-in convention used by the VoltoPlus simulator.
- Negative P represents the configured grid-import convention.
- Phase currents are negative to represent feed-in, independently of the positive active-power value P.
- For an active heater target, the three phase currents are balanced and calculated from the resulting power at nominal 230 V per phase: I1 = I2 = I3 = -P / (3 × 230 V).
- A zero-watt heater target produces zero power and zero phase currents; the configured household-surplus offset is ignored.

## License

AGPL-3.0-only
