"""Golden-response and protocol compatibility tests for all simulator interfaces."""

from __future__ import annotations

import asyncio
import json
import struct
from types import SimpleNamespace

from custom_components.voltoplus.http_server import (
    build_fronius_active_device_info,
    build_fronius_inverter_info,
    build_fronius_inverter_realtime,
    build_fronius_meter_realtime,
    build_fronius_power_flow,
    build_values_payload,
    VoltoPlusHttpServer,
)
from custom_components.voltoplus.modbus_server import VoltoPlusModbusServer


def test_voltoplus_wire_response_matches_complete_observed_schema() -> None:
    from datetime import datetime, timezone

    now = datetime(2026, 12, 19, 5, 19, 53, tzinfo=timezone.utc)
    payload = build_values_payload(
        {
            "U1": 229.28,
            "U2": 230.57,
            "U3": 230.53,
            "I1": 0.45,
            "I2": 1.44,
            "I3": 0.921,
            "P": 405,
            "p1": 135,
            "p2": 135,
            "p3": 135,
            "fwdEn": 3358,
            "rvsEn": 541,
            "LEDS": 1,
            "LEDP": 2,
        },
        now,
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
            {"id": "p1", "value": "135"},
            {"id": "p2", "value": "135"},
            {"id": "p3", "value": "135"},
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
            {
                "id": "date_time",
                "value": {
                    "year": 2026,
                    "month": 12,
                    "day": 19,
                    "hour": 5,
                    "minute": 19,
                    "second": 53,
                },
            },
        ]
    }
    assert all(
        isinstance(item["value"], str)
        for item in payload["json_values"]
        if item["id"] != "date_time"
    )
    assert json.loads(json.dumps(payload)) == payload


def test_voltoplus_missing_values_use_complete_schema_defaults() -> None:
    from datetime import datetime, timezone

    payload = build_values_payload(
        {}, datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    )
    values = payload["json_values"]
    assert [item["id"] for item in values] == [
        "U1", "U2", "U3", "I1", "I2", "I3", "P", "p1", "p2", "p3", "fwdEn", "rvsEn",
        "AO1", "AO2", "my-PV1", "abl1", "DO1", "DO2", "LEDS", "LEDP",
        "date_time",
    ]
    assert [item["value"] for item in values[:-1]] == [
        "23000", "23000", "23000",
        "0", "0", "0", "0", "0", "0", "0",
        "3358", "541",
        "0", "0", "0", "0", "0", "0", "1", "2",
    ]
    assert len(values[:-1]) == 20
    assert values[-1]["value"] == {
        "year": 2026, "month": 1, "day": 2,
        "hour": 3, "minute": 4, "second": 5,
    }


def test_fronius_powerflow_returns_coherent_meter_data_without_battery() -> None:
    request = SimpleNamespace(query={})
    now = __import__("datetime").datetime(
        2026, 12, 19, 12, 30, 0, tzinfo=__import__("datetime").timezone.utc
    )

    feed_in = build_fronius_power_flow({"P": 2500}, request, now)
    grid_import = build_fronius_power_flow({"P": -1200}, request, now)
    data = feed_in["Body"]["Data"]
    site = data["Site"]
    inverter = data["Inverters"]["1"]

    assert site == {
        "BackupMode": False,
        "E_Day": None,
        "E_Total": 6850000.0,
        "E_Year": None,
        "Meter_Location": "grid",
        "Mode": "bidirectional",
        "P_Grid": -2500.0,
        "P_Load": -500.0,
        "P_PV": 3000.0,
        "rel_Autonomy": 100.0,
        "rel_SelfConsumption": 16.67,
    }
    assert inverter == {
        "DT": 1,
        "E_Day": None,
        "E_Total": 6850000.0,
        "E_Year": None,
        "P": 3000,
    }
    assert data["SecondaryMeters"] == {}
    assert data["Smartloads"] == {"OhmpilotEcos": {}, "Ohmpilots": {}}
    assert data["Version"] == "13"
    assert "P_Akku" not in site
    assert "BatteryStandby" not in site
    assert "SOC" not in inverter
    assert "Battery_Mode" not in inverter
    assert site["E_Day"] is None
    assert site["E_Year"] is None
    assert inverter["E_Day"] is None
    assert inverter["E_Year"] is None

    imported_site = grid_import["Body"]["Data"]["Site"]
    assert imported_site["P_Grid"] == 1200.0
    assert imported_site["P_Load"] == -1200.0
    assert imported_site["P_PV"] == 0.0
    assert imported_site["rel_Autonomy"] == 0.0
    assert imported_site["rel_SelfConsumption"] is None

    idle_site = build_fronius_power_flow({"P": 0}, request, now)["Body"]["Data"]["Site"]
    assert idle_site["P_Grid"] == 0.0
    assert idle_site["P_Load"] == 0.0
    assert idle_site["P_PV"] == 0.0
    assert idle_site["rel_SelfConsumption"] is None

    assert feed_in["Head"] == {
        "RequestArguments": {},
        "Status": {"Code": 0, "Reason": "", "UserMessage": ""},
        "Timestamp": "2026-12-19T12:30:00+00:00",
    }


def test_fronius_powerflow_http_json_uses_observed_pretty_format() -> None:
    payload = build_fronius_power_flow({"P": 0}, SimpleNamespace(query={}))
    response = VoltoPlusHttpServer._json_response(
        SimpleNamespace(), payload, indent=3
    )
    body = response.body.decode("utf-8")

    assert body.startswith('{\n   "Body" :\n   {\n      "Data" :\n      {')
    assert '\n         "Inverters" :\n         {' in body
    assert '\n               "DT" : 1' in body
    assert '"SecondaryMeters" : {}' in body
    assert json.loads(body) == payload


def test_fronius_discovery_advertises_virtual_inverter_one() -> None:
    system_request = SimpleNamespace(query={"DeviceClass": "System"})
    inverter_request = SimpleNamespace(query={"DeviceClass": "Inverter"})

    assert build_fronius_inverter_info(system_request)["Body"] == {"Data": {}}
    assert build_fronius_active_device_info(system_request)["Body"] == {
        "Data": {
            "Inverter": {"1": {"DT": 1}},
            "Meter": {"0": {"DT": -1, "Serial": "00000000"}},
            "Ohmpilot": {},
            "Storage": {"0": {"DT": -1}},
        }
    }
    assert build_fronius_active_device_info(inverter_request)["Body"] == {
        "Data": {"1": {"DT": 1}}
    }


def test_fronius_common_inverter_data_matches_value_unit_schema() -> None:
    request = SimpleNamespace(query={
        "Scope": "Device",
        "DeviceId": "1",
        "DataCollection": "CommonInverterData",
    })
    now = __import__("datetime").datetime(
        2026, 12, 20, 10, 0, 0, tzinfo=__import__("datetime").timezone.utc
    )
    payload = build_fronius_inverter_realtime(
        {
            "P": 2500,
            "fronius_pv_power_w": 3000,
            "fronius_energy_day_wh": 2000,
            "fronius_energy_year_wh": 1250000,
            "fronius_energy_total_wh": 6850000,
        },
        request,
        now,
    )
    values = payload["Body"]["Data"]
    assert values["PAC"] == {"Value": 3000.0, "Unit": "W"}
    assert values["UAC"] == {"Value": 230.0, "Unit": "V"}
    assert values["IAC"] == {"Value": 13.18, "Unit": "A"}
    assert values["FAC"] == {"Value": 50.0, "Unit": "Hz"}
    assert values["SAC"] == {"Value": 3030.3, "Unit": "VA"}
    assert values["DAY_ENERGY"] == {"Value": None, "Unit": "Wh"}
    assert values["YEAR_ENERGY"] == {"Value": None, "Unit": "Wh"}
    assert values["TOTAL_ENERGY"] == {"Value": 6850000.0, "Unit": "Wh"}
    assert values["UDC"] == {"Value": 300.0, "Unit": "V"}
    assert values["UDC_2"] == {"Value": 620.0, "Unit": "V"}
    assert values["IDC"] == {"Value": 5.0, "Unit": "A"}
    assert values["IDC_2"] == {"Value": 2.42, "Unit": "A"}
    assert values["UDC_3"] == {"Value": None, "Unit": "V"}
    assert values["UDC_4"] == {"Value": None, "Unit": "V"}
    assert values["IDC_3"] == {"Value": None, "Unit": "A"}
    assert values["IDC_4"] == {"Value": None, "Unit": "A"}
    assert values["DeviceStatus"] == {
        "ErrorCode": 0,
        "InverterState": "Running",
        "StatusCode": 7,
    }
    assert payload["Head"]["RequestArguments"] == {
        "Scope": "Device",
        "DeviceId": "1",
        "DataCollection": "CommonInverterData",
        "DeviceClass": "Inverter",
    }
    assert json.loads(json.dumps(payload)) == payload


def _decode_signed_register(value: int) -> int:
    return value - 65536 if value >= 32768 else value


def test_victron_modbus_response_maps_feed_in_to_negative_grid_registers() -> None:
    request_pdu = bytes.fromhex("03 03 34 00 03")
    response, details = VoltoPlusModbusServer.build_response(
        0x1234, 0, 100, request_pdu, {"P": 2500}
    )

    assert response[:7] == bytes.fromhex("12 34 00 00 00 09 64")
    assert response[7:9] == bytes.fromhex("03 06")
    registers = [
        int.from_bytes(response[index:index + 2], "big")
        for index in (9, 11, 13)
    ]
    assert [_decode_signed_register(value) for value in registers] == [-833, -833, -833]
    assert details["register_values"] == {
        "820": -833,
        "821": -833,
        "822": -833,
    }


def test_victron_grid_registers_reverse_sign_for_grid_import() -> None:
    response, _ = VoltoPlusModbusServer.build_response(
        7, 0, 100, bytes.fromhex("04 03 34 00 03"), {"P": -1200}
    )
    registers = [
        int.from_bytes(response[index:index + 2], "big")
        for index in (9, 11, 13)
    ]
    assert [_decode_signed_register(value) for value in registers] == [400, 400, 400]


def test_victron_rejects_unknown_registers_and_all_write_functions() -> None:
    unknown_register, _ = VoltoPlusModbusServer.build_response(
        1, 0, 100, bytes.fromhex("03 03 2B 00 01"), {"P": 2500}
    )
    assert unknown_register[7:] == bytes.fromhex("83 02")

    write_register, details = VoltoPlusModbusServer.build_response(
        2, 0, 100, bytes.fromhex("06 03 34 00 7B"), {"P": 2500}
    )
    assert write_register[7:] == bytes.fromhex("86 01")
    assert details["write_rejected"] is True


def test_victron_modbus_server_answers_reads_and_never_applies_writes() -> None:
    async def exercise_server() -> None:
        coordinator = SimpleNamespace(data={"P": 2500})
        server = VoltoPlusModbusServer("127.0.0.1", coordinator, 0)
        await server.async_start()
        assert server._server is not None
        port = server._server.sockets[0].getsockname()[1]

        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        read_frame = (
            struct.pack(">HHHB", 1, 0, 6, 100)
            + bytes.fromhex("03 03 34 00 03")
        )
        writer.write(read_frame)
        await writer.drain()

        response = await asyncio.wait_for(reader.readexactly(15), timeout=1)
        assert response[:7] == bytes.fromhex("00 01 00 00 00 09 64")
        assert response[7:9] == bytes.fromhex("03 06")
        registers = [
            _decode_signed_register(int.from_bytes(response[index:index + 2], "big"))
            for index in (9, 11, 13)
        ]
        assert registers == [-833, -833, -833]

        write_frame = (
            struct.pack(">HHHB", 2, 0, 6, 100)
            + bytes.fromhex("06 03 34 00 7B")
        )
        writer.write(write_frame)
        await writer.drain()
        write_response = await asyncio.wait_for(reader.readexactly(9), timeout=1)
        assert write_response[7:] == bytes.fromhex("86 01")
        assert coordinator.data["P"] == 2500
        assert server.rejected_write_count == 1
        assert server.response_count == 2
        assert any(
            event.get("ereignis") == "modbus_telegramm"
            and event.get("unit_id") == 100
            and event.get("antwort_gesendet") is True
            for event in server.recent_events
        )

        writer.close()
        await writer.wait_closed()
        await server.async_stop()

    asyncio.run(exercise_server())


def test_all_three_protocols_share_the_same_virtual_feed_in() -> None:
    data = {"P": 2500}
    voltplus = build_values_payload(data)
    fronius = build_fronius_power_flow(data, SimpleNamespace(query={}))
    victron, _ = VoltoPlusModbusServer.build_response(
        9, 0, 100, bytes.fromhex("03 03 34 00 03"), data
    )

    voltplus_values = {item["id"]: item["value"] for item in voltplus["json_values"]}
    assert voltplus_values["P"] == "2500"
    assert [voltplus_values[key] for key in ("p1", "p2", "p3")] == ["833", "833", "833"]
    assert voltplus["json_values"][-1]["id"] == "date_time"
    assert fronius["Body"]["Data"]["Site"]["P_Grid"] == -2500.0
    phase_grid_w = [
        _decode_signed_register(int.from_bytes(victron[index:index + 2], "big"))
        for index in (9, 11, 13)
    ]
    assert phase_grid_w == [-833, -833, -833]
    assert sum(phase_grid_w) == -2499


def test_legacy_all_endpoint_returns_nginx_style_404() -> None:
    server = VoltoPlusHttpServer(
        SimpleNamespace(), SimpleNamespace(data={}), "127.0.0.1", 0
    )
    response = asyncio.run(server._handle_all_not_found(SimpleNamespace()))
    body = response.body.decode("utf-8")

    assert response.status == 404
    assert response.content_type == "text/html"
    assert response.headers["Server"] == "nginx"
    assert "<title>404 Not Found</title>" in body
    assert "<center>nginx</center>" in body


def test_fronius_smart_meter_device_scope_reports_import_export_and_counters() -> None:
    from datetime import datetime, timezone

    now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
    export_request = SimpleNamespace(query={"Scope": "Device", "DeviceId": "0"})
    export = build_fronius_meter_realtime(
        {
            "P": 3000,
            "p1": 1000,
            "p2": 1000,
            "p3": 1000,
            "U1": 230,
            "U2": 231,
            "U3": 229,
            "energy_import_kwh": 54.1,
            "energy_export_kwh": 335.8,
        },
        export_request,
        now,
    )
    meter = export["Body"]["Data"]
    assert meter["Meter_Location_Current"] == 0
    assert meter["PowerReal_P_Phase_1"] == -1000.0
    assert meter["PowerReal_P_Phase_2"] == -1000.0
    assert meter["PowerReal_P_Phase_3"] == -1000.0
    assert meter["PowerReal_P_Sum"] == -3000.0
    assert meter["EnergyReal_WAC_Sum_Consumed"] == 54100.0
    assert meter["EnergyReal_WAC_Sum_Produced"] == 335800.0
    assert meter["EnergyReal_WAC_Plus_Absolute"] == 54100.0
    assert meter["EnergyReal_WAC_Minus_Absolute"] == 335800.0
    assert meter["Enable"] == meter["Visible"] == 1
    assert meter["Details"] == {
        "Manufacturer": "Fronius",
        "Model": "Smart_Meter_63A",
    }
    assert meter["TimeStamp"] == int(now.timestamp())
    assert export["Head"]["RequestArguments"]["DeviceClass"] == "Meter"

    import_request = SimpleNamespace(query={"Scope": "Device", "DeviceId": "0"})
    imported = build_fronius_meter_realtime(
        {
            "P": -1200,
            "p1": -400,
            "p2": -400,
            "p3": -400,
            "energy_import_kwh": 55.0,
            "energy_export_kwh": 335.8,
        },
        import_request,
        now,
    )["Body"]["Data"]
    assert imported["PowerReal_P_Phase_1"] == 400.0
    assert imported["PowerReal_P_Phase_2"] == 400.0
    assert imported["PowerReal_P_Phase_3"] == 400.0
    assert imported["PowerReal_P_Sum"] == 1200.0
    assert imported["EnergyReal_WAC_Sum_Consumed"] == 55000.0
    assert imported["EnergyReal_WAC_Sum_Produced"] == 335800.0

    idle = build_fronius_meter_realtime(
        {"P": 0, "energy_import_kwh": 55.0, "energy_export_kwh": 335.8},
        import_request,
        now,
    )["Body"]["Data"]
    assert idle["PowerReal_P_Sum"] == 0.0
    assert idle["PowerReal_P_Phase_1"] == 0.0
    assert idle["Current_AC_Sum"] == 0.0


def test_fronius_smart_meter_system_scope_and_unknown_device() -> None:
    system_request = SimpleNamespace(query={"Scope": "System"})
    system = build_fronius_meter_realtime({"P": 900}, system_request)
    assert set(system["Body"]["Data"]) == {"0"}
    assert system["Body"]["Data"]["0"]["PowerReal_P_Sum"] == -900.0

    unknown_device = build_fronius_meter_realtime(
        {"P": 900},
        SimpleNamespace(query={"Scope": "Device", "DeviceId": "7"}),
    )
    assert unknown_device["Body"]["Data"] == {}


def test_fronius_smart_meter_phase_power_sums_to_grid_power() -> None:
    request = SimpleNamespace(query={"Scope": "Device", "DeviceId": "0"})
    meter = build_fronius_meter_realtime(
        {"P": 1234, "p1": 300, "p2": 400, "p3": 500},
        request,
    )["Body"]["Data"]
    phase_sum = sum(
        meter[f"PowerReal_P_Phase_{phase}"] for phase in (1, 2, 3)
    )
    assert phase_sum == meter["PowerReal_P_Sum"] == -1234.0



def test_fronius_inverter_realtime_does_not_invent_household_load() -> None:
    request = SimpleNamespace(query={
        "Scope": "Device",
        "DeviceId": "1",
        "DataCollection": "CommonInverterData",
    })
    payload = build_fronius_inverter_realtime({"P": 50}, request)
    assert payload["Body"]["Data"]["PAC"] == {"Value": 50.0, "Unit": "W"}

    idle_payload = build_fronius_inverter_realtime({"P": 0}, request)
    assert idle_payload["Body"]["Data"]["PAC"] == {"Value": 0.0, "Unit": "W"}
