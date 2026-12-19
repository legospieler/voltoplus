"""Golden-response and protocol diagnostics tests for all simulator interfaces."""

from __future__ import annotations

import asyncio
import json
import struct
from types import SimpleNamespace

from custom_components.voltoplus.http_server import (
    build_fronius_active_device_info,
    build_fronius_inverter_info,
    build_fronius_power_flow,
    build_values_payload,
)
from custom_components.voltoplus.modbus_server import VoltoPlusModbusServer


def test_voltoplus_wire_response_matches_observed_schema() -> None:
    payload = build_values_payload(
        {
            "U1": 229.28,
            "U2": 230.57,
            "U3": 230.53,
            "I1": 0.45,
            "I2": 1.44,
            "I3": 0.921,
            "P": 405,
        }
    )

    assert payload == {
        "json_values": [
            {"id": "U1", "value": "22928"},
            {"id": "U2", "value": "23057"},
            {"id": "U3", "value": "23053"},
            {"id": "I1", "value": "450"},
            {"id": "I2", "value": "1440"},
            {"id": "I3", "value": "921"},
            {"id": "P", "value": "405"},
        ]
    }
    assert all(isinstance(item["value"], str) for item in payload["json_values"])
    # The wire payload must remain compact JSON-compatible data, not Python-only values.
    assert json.loads(json.dumps(payload)) == payload


def test_voltoplus_missing_values_use_documented_defaults() -> None:
    assert build_values_payload({}) == {
        "json_values": [
            {"id": "U1", "value": "23000"},
            {"id": "U2", "value": "23000"},
            {"id": "U3", "value": "23000"},
            {"id": "I1", "value": "0"},
            {"id": "I2", "value": "0"},
            {"id": "I3", "value": "0"},
            {"id": "P", "value": "0"},
        ]
    }


def test_fronius_powerflow_inverts_voltoplus_grid_sign() -> None:
    request = SimpleNamespace(query={})
    now = __import__("datetime").datetime(
        2026, 12, 19, 12, 30, 0, tzinfo=__import__("datetime").timezone.utc
    )

    feed_in = build_fronius_power_flow({"P": 2500}, request, now)
    grid_import = build_fronius_power_flow({"P": -1200}, request, now)

    assert feed_in["Body"]["Data"]["Site"] == {"P_Grid": -2500.0}
    assert grid_import["Body"]["Data"]["Site"] == {"P_Grid": 1200.0}
    assert feed_in["Head"] == {
        "RequestArguments": {},
        "Status": {"Code": 0, "Reason": "", "UserMessage": ""},
        "Timestamp": "2026-12-19T12:30:00+00:00",
    }
    assert feed_in["Version"] == "12"


def test_fronius_discovery_responses_do_not_fabricate_devices() -> None:
    request = SimpleNamespace(query={"DeviceClass": "System"})

    assert build_fronius_inverter_info(request)["Body"] == {"Data": {}}
    assert build_fronius_active_device_info(request)["Body"] == {
        "Data": {"Inverter": {}, "Meter": {}}
    }


def test_victron_modbus_read_request_is_decoded_as_unit_100_register_read() -> None:
    # FC03, Unit-ID 100, starting at register 820, quantity 3.
    pdu = bytes.fromhex("03 03 34 00 03")
    decoded = VoltoPlusModbusServer._decode_pdu(pdu)

    assert decoded == {
        "function_name": "Read Holding Registers",
        "start_address": 820,
        "quantity_or_value": 3,
    }


def test_victron_listener_is_still_diagnostic_only_and_sends_no_response() -> None:
    async def exercise_listener() -> None:
        server = VoltoPlusModbusServer("127.0.0.1", 0)
        await server.async_start()
        assert server._server is not None
        port = server._server.sockets[0].getsockname()[1]

        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        # MBAP transaction=1, protocol=0, length=6, Unit-ID=100; FC03 820..822.
        frame = struct.pack(">HHHB", 1, 0, 6, 100) + bytes.fromhex("03 03 34 00 03")
        writer.write(frame)
        await writer.drain()

        try:
            response = await asyncio.wait_for(reader.read(1), timeout=0.1)
        except TimeoutError:
            response = b""

        assert response == b""
        assert any(
            event.get("ereignis") == "modbus_telegramm"
            and event.get("unit_id") == 100
            and event.get("details", {}).get("start_address") == 820
            and event.get("antwort_gesendet") is False
            for event in server.recent_events
        )

        writer.close()
        await writer.wait_closed()
        await server.async_stop()

    asyncio.run(exercise_listener())
