# VoltoPlus Simulator for Home Assistant

A Home Assistant custom integration that emulates the local HTTP values interface of a my-PV VoltoPlus for SmartPV/Pelletronic integration testing.

> **Protocol status:** The response envelope and fields are based on observed VoltoPlus devices. The only local measurement endpoint currently confirmed by the available device examples is `GET /api/v1/values`. Unknown requests are logged so additional firmware-specific endpoints can be identified from real traffic rather than guessed.

## EVCC heating device

The integration exposes the entities required by EVCC's Home Assistant charger template:

- `sensor.voltoplus_heizstab_status`: `B` in standby, `C` while the selected ÖkoFEN Power2Heat feedback reports positive output.
- `binary_sensor.voltoplus_heizstab_freigegeben`: whether the heater is enabled in the integration.
- `switch.voltoplus_heizstab_freigabe`: enables or disables the heater output.
- `number.voltoplus_maximaler_heizstrom_evcc`: EVCC current limit in amperes, with 0.1 A steps.
- `number.voltoplus_heizleistung_evcc_sollwert`: direct power target in watts, retained for manual control.

Example EVCC configuration:

```yaml
chargers:
  - name: oekofen_heizstab
    type: template
    template: homeassistant
    uri: http://homeassistant.local:8123
    status: sensor.voltoplus_heizstab_status
    enabled: binary_sensor.voltoplus_heizstab_freigegeben
    enable: switch.voltoplus_heizstab_freigabe
    setMaxCurrent: number.voltoplus_maximaler_heizstrom_evcc
    milliamps:
    power: sensor.voltoplus_wirkleistung_p
    currentL1: sensor.voltoplus_strom_i1
    currentL2: sensor.voltoplus_strom_i2
    currentL3: sensor.voltoplus_strom_i3
    voltageL1: sensor.voltoplus_spannung_u1
    voltageL2: sensor.voltoplus_spannung_u2
    voltageL3: sensor.voltoplus_spannung_u3
    heating:
    integrateddevice:
```

The current limit is converted to a balanced three-phase power target using 230 V per phase (`P = I × 3 × 230 V`). The configured ÖkoFEN household-surplus offset is added by the coordinator only while the requested target is above zero. Disabling the switch forces the reported VoltoPlus power and phase currents to zero without discarding EVCC's last current target. The status sensor follows the actual ÖkoFEN Power2Heat feedback, not merely the enable switch.

## Features

- Embedded HTTP server, default listener `0.0.0.0:80`.
- `GET /api/v1/values` returns the VoltoPlus `json_values` array with the observed field IDs and wire types.
- `GET /health` is a simulator-only health check; it is not presented as a native VoltoPlus endpoint.
- No-cache response headers and permissive CORS header matching observed device responses.
- Logs every incoming request, including method, path/query, selected non-sensitive headers, response status/size and duration.
- Unknown paths and unsupported methods are recorded as warnings and receive JSON 404 responses.
- EVCC-compatible Home Assistant heating-device entities with a current limit, enable switch, enabled feedback and B/C heating status.
- Balanced three-phase measurements are derived from the EVCC current target and configured ÖkoFEN offset.

## Local API compatibility

The response follows the observed structure:

```json
{
  "json_values": [
    {"id": "U1", "value": "23000"},
    {"id": "U2", "value": "23000"},
    {"id": "U3", "value": "23000"},
    {"id": "I1", "value": "3623"},
    {"id": "I2", "value": "3623"},
    {"id": "I3", "value": "3623"},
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

Inspect the attributes of the **HTTP-Anfragen** sensor. Authorization and cookie headers are deliberately not stored. Request logging shows which endpoints the Pelletronic requests, but not which individual fields it parses from a complete JSON response; that requires changing one response value at a time. Unknown paths remain visible in the diagnostic sensor for later implementation.

## Power convention

- Positive P: simulator's configured export/feed-in convention.
- Negative P: simulator's configured grid-import convention.
- Phase currents are emitted as magnitudes; the real device's current-direction semantics are not yet confirmed.
- In automatic mode, current is calculated evenly across three phases at nominal 230 V, with the same sign as P.
- In manual mode, all U, I and P values are independent. The chosen sign convention must still be checked against the real VoltoPlus/Pelletronic interpretation.

## License

AGPL-3.0-only
