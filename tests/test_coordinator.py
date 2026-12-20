"""Unit tests for the EVCC-to-three-phase Sollwert calculation."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from custom_components.voltoplus.coordinator import VoltoPlusCoordinator


def _state(value: str, unit: str = "W"):
    return SimpleNamespace(
        state=value,
        attributes={"unit_of_measurement": unit},
    )


def _coordinator(*, offset_w: float, actual_power_w: float):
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
    return coordinator


def test_sollwert_adds_oekofen_offset_and_subtracts_actual_consumption():
    coordinator = _coordinator(offset_w=100, actual_power_w=60)

    data = asyncio.run(coordinator._async_update_data())

    # 0.7 A EVCC total * 230 V = 161 W.
    # 161 W surplus - 60 W actual load + 100 W control offset = 201 W.
    assert data["P"] == 201
    assert data["p1"] == data["p2"] == data["p3"] == 67
    expected_phase_current = -67 / 230
    assert data["I1"] == data["I2"] == data["I3"] == expected_phase_current


def test_sollwert_is_clamped_after_all_components_are_applied():
    coordinator = _coordinator(offset_w=100, actual_power_w=300)

    data = asyncio.run(coordinator._async_update_data())

    # 161 W - 300 W + 100 W = -39 W, so simulated feed-in is zero.
    assert data["P"] == 0
    assert data["p1"] == data["p2"] == data["p3"] == 0
    assert data["I1"] == data["I2"] == data["I3"] == 0
