# VoltoPlus Simulator for Home Assistant

A Home Assistant custom integration that emulates the HTTP values endpoint of a my-PV VoltoPlus for local SmartPV/Pelletronic integration testing.

> **Protocol status:** The exact request/response contract used by an ÖkoFEN Pelletronic is still being verified. This is a test target, not a confirmed drop-in replacement.

## Features

- Embedded HTTP server, default listener `0.0.0.0:80`.
- `GET /api/v1/values` serves the simulated phase voltage/current and active power.
- `GET /health` reports server status.
- Logs every incoming request, including method, path/query, selected non-sensitive headers, response status/size and duration.
- Unknown paths and unsupported methods are recorded as warnings and receive JSON 404 responses.
- The `HTTP-Anfragen` sensor exposes request totals and the latest 20 requests; up to 100 are kept in memory.
- Automatic mode generates three-phase values from a signed power setpoint with configurable 0–20% variation.
- Manual mode lets you set U1/U2/U3, I1/I2/I3 and P independently. No current or power value is derived from another manual value.
- Manual measurements are available as Home Assistant number entities and are served immediately by the HTTP endpoint.
- Energy counters are integrated from the active power value over time.

## Manual measurement tests

Turn on the **Manuelle Messwerte** switch. Then set the seven independent number entities:
- Manuelle Spannung L1/L2/L3 (V)
- Manueller Strom L1/L2/L3 (A)
- Manuelle Wirkleistung (W)

Changing one value does not automatically alter the others. This is intentional: it enables differential tests to determine whether the Pelletronic uses U, I, or P. For example, hold U and I constant and change only P, then observe the Pelletronic's `/all?` values. Return to automatic mode with the switch.

The **Simulation aktiv** switch remains a separate master enable. When switched off, reported current and power are zero; voltage remains available.

## Installation

### HACS / Home Assistant Marketplace

Add `legospieler/voltoplus` as a custom repository in HACS / Marketplace, select **Integration**, install **VoltoPlus Simulator**, restart Home Assistant, then add it under Settings → Devices & services → Add integration.

### Manual installation

Copy `custom_components/voltoplus` into `<HA config>/custom_components/voltoplus/`, restart Home Assistant, then add the integration.

## Network / port

For Home Assistant running with Docker `network_mode: host`, no Docker ports mapping is required. TCP port 80 must be free. Use `0.0.0.0` to accept LAN connections. Do not expose this unauthenticated simulator to the public internet.

## HTTP diagnostics

Inspect the attributes of the **HTTP-Anfragen** sensor. Authorization and cookie headers are deliberately not stored. Request logging shows which endpoints the Pelletronic requests, but not which individual fields it parses from a complete JSON response; that requires changing one response value at a time.

## Power convention

- Positive P: simulated export/feed-in.
- Negative P: simulated grid import.
- In automatic mode, current is calculated evenly across three phases at nominal 230 V.
- In manual mode, all U, I and P values are independent. The chosen sign convention must still be checked against the real VoltoPlus/Pelletronic interpretation.

## License

AGPL-3.0-only
