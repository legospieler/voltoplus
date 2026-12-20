"""Unit tests for the EVCC-to-VoltoPlus power calculation."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from custom_components.voltoplus.coordinator import VoltoPlusCoordinator


def _state(value: str, unit: str = "W"):
    return SimpleNamespace(
        state=value,
        attributes={"unit_of_measurement": unit},
    )


def _coordinator(*, offset_w: float, actual_power_w: float, additional_offset_w: float = 0):
    states = {
        "sensor.oekofen_offset": _state(str(offset_w)),
        "sensor.oekofen_power": _state(str(actual_power_w)),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    coordinator = VoltoPlusCoordinator(
        hass,
        power_offset_entity_id="sensor.oekofen_offset",
        power2heat_power_entity_id="sensor.oekofen_power",
    )
    coordinator.heater_target_current_a = 0.7
    coordinator.additional_power_offset_w = additional_offset_w
    return coordinator


def test_sollwert_adds_oekofen_and_additional_offsets_and_subtracts_actual_consumption():
    coordinator = _coordinator(
        offset_w=100, actual_power_w=60, additional_offset_w=50
    )

    data = asyncio.run(coordinator._async_update_data())

    # 0.7 A * 230 V + 100 W ÖkoFEN offset + 50 W local offset - 60 W
    # measured consumption = 251 W.
    assert data["P"] == 251
    assert data["p1"] == 251
    assert data["p2"] == data["p3"] == 0
    assert data["I1"] == -251 / 230
    assert data["I2"] == data["I3"] == 0


def test_additional_offset_can_reduce_the_simulated_feed_in():
    coordinator = _coordinator(
        offset_w=100, actual_power_w=60, additional_offset_w=-75
    )

    data = asyncio.run(coordinator._async_update_data())

    assert data["P"] == 126
    assert data["p1"] == 126
    assert data["I1"] == -126 / 230


def test_sollwert_is_clamped_after_all_components_are_applied():
    coordinator = _coordinator(
        offset_w=100, actual_power_w=300, additional_offset_w=50
    )

    data = asyncio.run(coordinator._async_update_data())

    # 161 W - 300 W + 100 W + 50 W = 11 W.
    assert data["P"] == 11
    assert data["p1"] == 11
    assert data["p2"] == data["p3"] == 0


def test_negative_voltoplus_power_represents_positive_grid_import():
    coordinator = _coordinator(
        offset_w=0, actual_power_w=3000, additional_offset_w=0
    )
    coordinator.heater_target_current_a = 2000 / 230

    data = asyncio.run(coordinator._async_update_data())

    # EVCC requests 2000 W while ÖkoFEN still consumes 3000 W:
    # VoltoPlus must report 1000 W grid import, not clamp the value to zero.
    assert data["P"] == -1000
    assert data["p1"] == -1000
    assert data["p2"] == data["p3"] == 0
    assert data["I1"] == 1000 / 230
    assert data["I2"] == data["I3"] == 0
    assert data["fronius_load_power_w"] == 0
    assert data["fronius_pv_power_w"] == 0


def test_negative_power_is_preserved_when_actual_consumption_exceeds_virtual_surplus():
    coordinator = _coordinator(
        offset_w=100, actual_power_w=400, additional_offset_w=-50
    )

    data = asyncio.run(coordinator._async_update_data())

    # 161 W + 100 W - 50 W - 400 W = -189 W (grid import).
    assert data["P"] == -189
    assert data["p1"] == -189
    assert data["p2"] == data["p3"] == 0
    assert data["I1"] == 189 / 230
    assert data["I2"] == data["I3"] == 0


def test_simulated_household_load_is_zero_during_feed_in():
    coordinator = _coordinator(offset_w=0, actual_power_w=0)

    data = asyncio.run(coordinator._async_update_data())

    assert data["P"] == 161
    assert data["fronius_load_power_w"] == 0
    assert data["fronius_pv_power_w"] == 161
