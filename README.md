# VoltoPlus Simulator for Home Assistant

A Home Assistant custom integration that emulates the local HTTP values interface of a my-PV VoltoPlus for SmartPV/Pelletronic integration testing.

> **Protocol status:** The response envelope and fields are based on observed VoltoPlus devices. The only local measurement endpoint currently confirmed by the available device examples is `GET /api/v1/values`. Unknown requests are logged so additional firmware-specific endpoints can be identified from real traffic rather than guessed.

## Features

- Embedded HTTP server, default listener `0.0.0.0:80`.
- `GET /api/v1/values` returns the VoltoPlus `json_values` array with the observed field IDs and wire types.
- `GET /health` is a simulator-only health check; it is not presented as a native VoltoPlus endpoint.
- No-cache response headers and permissive CORS header matching observed device responses.
- Logs every incoming request, including method, path/query, selected non-sensitive headers, response status/size and duration.
- Unknown paths and unsupported methods are recorded as warnings and receive JSON 404 responses.
- The `HTTP-Anfragen` sensor exposes request totals and the latest 20 requests; up to 100 are kept in memory.
- Automatic mode generates three-phase values from a signed power setpoint with configurable 0–20% variation.
- Manual mode lets you set U1/U2/U3, I1/I2/I3 and P independently. No current or power value is derived from another manual value.
- Energy counters are integrated from active power over time and exported as the VoltoPlus forward/reverse energy fields.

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

## Manual measurement tests

Turn on the **Manuelle Messwerte** switch. Then set the seven independent number entities:
- Manuelle Spannung L1/L2/L3 (V)
- Manueller Strom L1/L2/L3 (A)
- Manuelle Wirkleistung (W)

Changing one value does not automatically alter the others. This enables differential tests to determine whether the Pelletronic uses U, I, or P. For example, hold U and I constant and change only P, then observe the Pelletronic's `/all?` values. Return to automatic mode with the switch.

The **Simulation aktiv** switch remains a separate master enable. When switched off, reported current and power are zero; voltage remains available.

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
