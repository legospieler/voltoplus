"""Golden-response tests for the Fronius Solar API compatibility interface."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from custom_components.voltoplus.http_server import (
    build_fronius_active_device_info,
    build_fronius_inverter_info,
    build_fronius_inverter_realtime,
    build_fronius_meter_realtime,
    build_fronius_power_flow,
    VoltoPlusHttpServer,
)




def test_non_fronius_protocol_paths_are_not_served() -> None:
    async def exercise() -> None:
        from aiohttp import ClientSession

        server = VoltoPlusHttpServer(
            SimpleNamespace(),
            SimpleNamespace(data={"P": 0}),
            "127.0.0.1",
            0,
        )
        await server.async_start()
        assert server._runner is not None
        site = next(iter(server._runner.sites))
        port = site._server.sockets[0].getsockname()[1]
        async with ClientSession() as session:
            for path in ("/api/v1/values", "/health", "/all"):
                async with session.get(f"http://127.0.0.1:{port}{path}") as response:
                    assert response.status == 404
            async with session.get(
                f"http://127.0.0.1:{port}/solar_api/GetAPIVersion.cgi"
            ) as response:
                assert response.status == 200
                assert (await response.json())["APIVersion"] == 1
        await server.async_stop()

    asyncio.run(exercise())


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
