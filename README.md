# VoltoPlus Simulator for Home Assistant

A Home Assistant custom integration that derives a synthetic three-phase grid measurement from EVCC's heater current target and exposes it through VoltoPlus HTTP, Fronius Solar API and a read-only Victron GX Modbus TCP interface. The purpose is to let an ÖkoFEN Pelletronic read a controlled, virtual grid feed-in value.

> **Protocol status:** The VoltoPlus `GET /all` response is based on observed ÖkoFEN traffic and the VoltoPlus JSON shape. The Fronius and Victron endpoints implement the documented protocol envelopes/register semantics, but the exact protocol selected by a particular ÖkoFEN firmware must be confirmed from its request diagnostics.

## EVCC-driven virtual feed-in

The integration exposes the EVCC heater target as a current in amperes, matching the `setMaxCurrent` field of EVCC's `template:homeassistant` charger.

Relevant entities:

- `number.voltoplus_heater_max_current`: requested three-phase heater current in A (0–13 A, 0.1 A steps).
- `sensor.voltoplus_active_power`: calculated virtual feed-in power in W.
- `sensor.voltoplus_status`: `B` in standby, `C` while the selected ÖkoFEN Power2Heat feedback reports positive output.
- `switch.voltoplus_heater_enable` and `binary_sensor.voltoplus_heater_enabled`: optional manual enable/disable control in Home Assistant.

In EVCC's per-charger `template:homeassistant` configuration, set:

```yaml
setMaxCurrent: number.voltoplus_heater_max_current
```

The current target is converted internally to three-phase power using 230 V per phase (690 W per ampere). While the EVCC target is above zero, the configured ÖkoFEN household-surplus offset is added to that power. The offset is ignored at 0 A, so it cannot create feed-in on its own. This one calculated power value is shared by all three protocol adapters:

- VoltoPlus `P`: positive means feed-in.
- Fronius `Site.P_Grid`: negative means feed-in.
- Victron grid registers 820–822: negative means feed-in.

The phase currents exposed by VoltoPlus are balanced and negative to represent feed-in. The virtual value is not a claim about a physical grid meter reading; it is deliberately synthesized from EVCC's requested heater current and the selected ÖkoFEN offset sensor.

## Features

- Embedded HTTP server, default listener `0.0.0.0:80`.
- `GET /api/v1/values` and observed ÖkoFEN path `GET /all` return the same complete 21-field VoltoPlus `json_values` payload, including per-phase power `p1`–`p3`.
- Read-only Fronius Solar API V1 endpoints for API version discovery, PowerFlow, inverter info and active-device info.
- Read-only Victron GX Modbus TCP responder on port 502, Unit-ID 100 (and alias 0), supporting FC03/FC04 reads of signed grid-power registers 820–822.
- Modbus write functions are rejected; no register writes or equipment controls are performed.
- `GET /health` is a simulator-only health check.
- No-cache response headers and permissive CORS header matching observed device responses.
- HTTP diagnostics record each request and the exact response. `sensor.voltoplus_http_requests` exposes the latest 20 records; up to 100 are kept in memory.
- Modbus diagnostics record MBAP/PDU requests, returned register values, response frames, rejected writes and client addresses. `sensor.voltoplus_modbus_requests` exposes the latest 20 events.
- Sensitive HTTP parameter keys are redacted; diagnostic bodies are capped at 16,000 characters.
- Unknown HTTP paths and unsupported methods are recorded as warnings and receive an Apache-style HTML 404 response.
- EVCC-compatible ampere-based heater current target and optional Home Assistant enable controls.

## VoltoPlus HTTP compatibility

The response follows the observed structure with the simulator-specific per-phase power fields added:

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
    {"id": "p1", "value": "833"},
    {"id": "p2", "value": "833"},
    {"id": "p3", "value": "833"},
    {"id": "fwdEn", "value": "3358"},
    {"id": "rvsEn", "value": "541"},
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
      "hour": 5, "minute": 19, "second": 53
    }}
  ]
}
```

Wire scaling:
- Voltage U1–U3: volts × 100 (230.00 V → `"23000"`).
- Current I1–I3: amperes × 1000.
- Total active power P and per-phase active power p1–p3: integer watts as strings. The three phase values are balanced (P / 3), with the same sign convention as P.
- Cumulative energy counters `fwdEn` and `rvsEn` start above the last observed original-device values (3357 and 540) and accumulate in the original 0.1 kWh counter unit while simulated power is active. `fwdEn` accumulates positive VoltoPlus feed-in; `rvsEn` accumulates negative power/import.
- Auxiliary numeric fields: integer strings.
- The `date_time.value` field is an object containing local year, month, day, hour, minute and second.
- All 20 scalar `value` fields are strings; `date_time.value` is structured data.

The observed Pelletronic request is `GET /all`; it receives the same response as `GET /api/v1/values`.

## Fronius Solar API V1 compatibility

The following read-only routes are available on the same HTTP listener:

| Request | Purpose |
| --- | --- |
| `GET /solar_api/GetAPIVersion.cgi` | Returns API version 1 and base path `/solar_api/v1/`. |
| `GET /solar_api/v1/GetPowerFlowRealtimeData.fcgi` | Returns virtual grid power in `Body.Data.Site.P_Grid`. |
| `GET /solar_api/v1/GetInverterInfo.cgi` | Returns a protocol-shaped discovery envelope without invented device identity. |
| `GET /solar_api/v1/GetActiveDeviceInfo.cgi?DeviceClass=System` | Returns the system discovery envelope. |

The Fronius sign convention is inverted relative to VoltoPlus: `P_Grid = -P`. The PowerFlow response follows the observed Solar API V1.13 envelope and includes `Site`, `Inverters`, `SecondaryMeters`, `Smartloads` and `Version` under `Body.Data`. It represents a bidirectional, meter-equipped inverter without battery storage (`Mode: bidirectional`, `DT: 1`). Battery-specific fields (`P_Akku`, `BatteryStandby`, `SOC` and `Battery_Mode`) are omitted. The PowerFlow JSON is pretty-printed with three-space indentation to match the observed Fronius response format. To provide a complete, internally consistent power flow, the simulator models a 500 W household load while exporting; during grid import the grid supplies the full household load. PV power is calculated so that `P_Grid + P_Load + P_PV = 0`, using Fronius signs (positive grid power = import; negative `P_Load` = consumption; positive `P_PV` = production). Autonomy and self-consumption percentages are calculated from those values. Inverter/site energy counters are synthetic Wh counters with plausible initial readings and accumulate from simulated PV output during runtime; daily and yearly counters roll over. The inverter uses the observed device type `DT 1`; no physical model or serial number is claimed. Discovery endpoints remain compatibility stubs.

## Victron GX Modbus TCP compatibility

Victron's GX system data uses Unit-ID 100; Unit-ID 0 is also accepted as an alias. The responder supports:

| Register | Meaning | Data type | Virtual value |
| --- | --- | --- | --- |
| 820 | Grid power L1 | signed 16-bit W | `-P / 3` |
| 821 | Grid power L2 | signed 16-bit W | `-P / 3` |
| 822 | Grid power L3 | signed 16-bit W | `-P / 3` |

Both Holding Register (FC03) and Input Register (FC04) reads are supported. The three phases are balanced to match the VoltoPlus model. For example, a virtual feed-in of 2,500 W returns approximately -833 W on each phase. A virtual grid import (negative VoltoPlus P) returns positive Victron grid-register values.

Only registers 820–822 are currently implemented because these are the grid-power measurements required for the virtual feed-in. Requests for unsupported registers receive Modbus exception 02 (Illegal Data Address). Write functions are rejected with exception 01 (Illegal Function); they never change simulator data. The implementation does not pretend to provide PV, AC load, battery or energy-counter registers without corresponding configured source values.

## Protocol regression tests

Run locally:

```bash
python -m pip install pytest aiohttp
python -m pytest -q
```

The GitHub Actions workflow `Protocol tests` runs the same suite on pushes and pull requests. Tests cover VoltoPlus wire fields and scaling, Fronius PowerFlow sign conversion and discovery envelopes, and real Victron Modbus TCP responses including signed register values and rejected writes.

## Installation

### HACS / Home Assistant Marketplace

Add `legospieler/voltoplus` as a custom repository in HACS / Marketplace, select **Integration**, install **VoltoPlus Simulator**, restart Home Assistant, then add it under Settings → Devices & services → Add integration.

### Manual installation

Copy `custom_components/voltoplus` into `<HA config>/custom_components/voltoplus/`, restart Home Assistant, then add the integration.

## Network / diagnostics

For Home Assistant running with Docker `network_mode: host`, no Docker ports mapping is required. TCP ports 80 (HTTP) and 502 (Modbus TCP) must be available. Use `0.0.0.0` to accept LAN connections. Do not expose this unauthenticated simulator to the public internet.

Inspect `sensor.voltoplus_http_requests` and `sensor.voltoplus_modbus_requests` in Developer Tools → States. Their attributes contain the latest requests and response details. The integration keeps at most 100 records in memory; history is cleared when the integration reloads or Home Assistant restarts. The diagnostics show what the Pelletronic requested and exactly what was returned, but cannot prove which individual fields the Pelletronic actually uses.

## Power convention

- Positive VoltoPlus `P` represents synthetic feed-in; negative `P` represents grid import.
- VoltoPlus phase currents are negative for feed-in.
- Fronius `P_Grid` and Victron registers 820–822 use positive values for import and negative values for export.
- For an active EVCC target, phase currents and Victron grid registers are balanced across three phases.
- A zero-amp EVCC target produces zero virtual power; the configured offset is ignored.

## License

AGPL-3.0-only
