# VoltoPlus Simulator for Home Assistant

![VoltoPlus Simulator](brand/icon.png)


A Home Assistant custom integration that emulates the HTTP values endpoint of a my-PV VoltoPlus for local SmartPV/Pelletronic integration testing.

> **Protocol status:** This is an initial simulator implementation. The Loxone-facing VoltoPlus HTTP endpoint is known as `GET /api/v1/values`, with phase voltage/current and active power values. The exact request/response contract used by an ÖkoFEN Pelletronic has not yet been verified against a real device or packet capture. Treat this as a test target, not a confirmed drop-in replacement.

## Features

- Starts a small HTTP server as part of the integration lifecycle.
- Binds directly to the HA host network (no separate Docker port mapping when HA uses host networking).
- Default listener: `0.0.0.0:80`.
- `GET /api/v1/values` returns simulated `U1`, `U2`, `U3`, `I1`, `I2`, `I3`, and `P`.
- `GET /health` reports server status.
- Logs every incoming HTTP request, including method, path, query string, selected non-sensitive headers, response status, response size, and duration.
- Unknown paths and unsupported methods are recorded and highlighted as warnings; they receive a JSON `404` response.
- The `sensor.voltoplus_simulator_http_anfragen` diagnostic sensor exposes the total request count, unexpected-request count, latest request, latest unexpected request, and the latest 20 requests in its attributes.
- The in-memory diagnostic history keeps up to 100 requests and resets when the integration is restarted or reloaded.
- HA entities allow enabling/disabling the simulation, setting signed active power, and configuring random variation (0–20%).
- Initial output defaults to 2.5 kW with ±5% variation, so the endpoint produces plausible changing values immediately after setup.
- Energy counters are available as HA sensors; their exact VoltoPlus wire representation is intentionally not guessed.

## Installation

### HACS / Home Assistant Marketplace

Once this repository is public, add `legospieler/voltoplus` as a custom repository in HACS (older Home Assistant versions) or the built-in Marketplace (Home Assistant 2026.11 and newer). Select the **Integration** category and install **VoltoPlus Simulator**. Restart Home Assistant, then add it under Settings → Devices & services → Add integration. You can also use [this Home Assistant link](https://my.home-assistant.io/redirect/hacs_repository/?owner=legospieler&repository=voltoplus&category=integration) after the repository is public.

### Manual installation

Copy `custom_components/voltoplus` into the HA configuration directory:

```
<HA config>/custom_components/voltoplus/
```

Restart Home Assistant, then add **VoltoPlus Simulator** under Settings → Devices & services → Add integration.

## Network / port

For Home Assistant running with Docker `network_mode: host`, no Docker `ports:` mapping is required. The integration opens TCP port 80 on the HA host itself.

Port 80 must be free. Configure the listener address and port in the integration setup. Use `0.0.0.0` to accept connections from the LAN. Do not expose this unauthenticated simulator to the public internet.

## HTTP diagnostics

Open the HTTP-Anfragen sensor in Home Assistant and inspect its attributes. The request history includes the method and full path/query, so it will reveal whether the Pelletronic calls another endpoint or supplies query parameters. The HA log also contains one line per request. Authorization and cookie headers are deliberately not recorded.

This records which HTTP resources the Pelletronic requests. It cannot reveal which fields the Pelletronic reads from a JSON response when the server returns the complete document; that requires separate tests where individual response values are changed one at a time.

## Quick test

After adding the integration, query the endpoint from another LAN device:

```bash
curl http://<HOME-ASSISTANT-IP>/api/v1/values
```

The response contains the three phase voltages, three phase currents, and active power. The HA number controls change the simulated setpoint and variation while the endpoint remains available.

## Power convention in this simulator

- Positive `P`: simulated export / feed-in.
- Negative `P`: simulated grid import.
- Phase current values are magnitudes in amperes, distributed evenly over three phases at nominal 230 V.
- Voltage is nominally 230 V per phase.

This sign convention is explicit for testing and must be checked against the actual VoltoPlus/Pelletronic interpretation.

## Development

Python code is formatted for Home Assistant's runtime. The server is stopped when the config entry is unloaded. If the port is occupied, setup fails clearly instead of silently running without the API.

## License

AGPL-3.0-only
