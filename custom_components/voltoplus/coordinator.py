"""Coordinator for EVCC-driven VoltoPlus measurements."""

from __future__ import annotations

import logging
from datetime import datetime

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    DEFAULT_HEATER_MAX_CURRENT_A,
    DEFAULT_VOLTAGE_V,
    DOMAIN,
    HEATER_POWER_PER_AMP_W,
    UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


class VoltoPlusCoordinator(DataUpdateCoordinator[dict]):
    """Calculate simulated measurements from EVCC and ÖkoFEN."""

    def __init__(
        self,
        hass: HomeAssistant,
        power_offset_entity_id: str | None = None,
        power2heat_power_entity_id: str | None = None,
    ) -> None:
        self.heater_target_current_a = 0.0
        self.heater_enabled = True
        self.additional_power_offset_w = 0.0
        # Start above the last observed original VoltoPlus counters.
        # Values use the original protocol counter unit (0.1 kWh).
        self._fwd_energy_counter = 3358.0
        self._rvs_energy_counter = 541.0
        self._last_energy_update: datetime | None = None
        # Synthetic Fronius inverter production counters (Wh).
        self._fronius_energy_day_wh = 1850.0
        self._fronius_energy_year_wh = 1_250_000.0
        self._fronius_energy_total_wh = 6_850_000.0
        self._fronius_energy_day = datetime.now().astimezone().date()
        self._fronius_energy_year = datetime.now().astimezone().year
        self.power_offset_entity_id = power_offset_entity_id
        self.power2heat_power_entity_id = power2heat_power_entity_id
        super().__init__(
            hass, logger=_LOGGER, name=DOMAIN, update_interval=UPDATE_INTERVAL
        )

    def _get_power_offset(self) -> float:
        """Read the selected ÖkoFEN offset sensor and normalize it to watts."""
        if not self.power_offset_entity_id:
            return 0.0

        state = self.hass.states.get(self.power_offset_entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return 0.0

        try:
            offset = float(state.state)
        except (TypeError, ValueError):
            _LOGGER.warning(
                "Invalid power offset from %s: %s",
                self.power_offset_entity_id,
                state.state,
            )
            return 0.0

        unit = state.attributes.get("unit_of_measurement")
        if unit == "W":
            pass
        elif unit == "kW":
            offset *= 1000
        else:
            _LOGGER.warning(
                "Unsupported power offset unit from %s: %s",
                self.power_offset_entity_id,
                unit,
            )
            return 0.0

        return max(0.0, offset)

    def _get_power2heat_power(self) -> float:
        """Read ÖkoFEN's actual Power2Heat consumption and normalize it to watts."""
        if not self.power2heat_power_entity_id:
            return 0.0

        state = self.hass.states.get(self.power2heat_power_entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return 0.0

        try:
            power = float(state.state)
        except (TypeError, ValueError):
            _LOGGER.warning(
                "Invalid ÖkoFEN Power2Heat feedback from %s: %s",
                self.power2heat_power_entity_id,
                state.state,
            )
            return 0.0

        unit = state.attributes.get("unit_of_measurement")
        if unit == "W":
            pass
        elif unit == "kW":
            power *= 1000
        else:
            _LOGGER.warning(
                "Unsupported ÖkoFEN Power2Heat unit from %s: %s",
                self.power2heat_power_entity_id,
                unit,
            )
            return 0.0

        return max(0.0, power)

    def _is_heating(self) -> bool:
        """Return whether ÖkoFEN currently reports a positive heater output."""
        return self._get_power2heat_power() > 0.0

    async def _async_update_data(self) -> dict:
        """Calculate the values exposed through the VoltoPlus HTTP API."""
        target_current = (
            min(
                DEFAULT_HEATER_MAX_CURRENT_A,
                max(0.0, float(self.heater_target_current_a)),
            )
            if self.heater_enabled
            else 0.0
        )
        target_power = target_current * HEATER_POWER_PER_AMP_W
        # Combine EVCC power with both the ÖkoFEN offset sensor and the
        # independently adjustable local offset. Subtract measured heater
        # consumption only once. Keep the result signed: negative VoltoPlus
        # power represents positive grid import and tells ÖkoFEN to reduce
        # its output instead of making the simulated meter appear idle.
        virtual_surplus = (
            target_power
            + self._get_power_offset()
            + self.additional_power_offset_w
            if target_current > 0.0
            else 0.0
        )
        power = virtual_surplus - self._get_power2heat_power()
        # The complete signed grid power is assigned to L1 only. VoltoPlus
        # uses negative current for feed-in and positive current for import.
        current_l1 = 0.0 if power == 0.0 else -power / DEFAULT_VOLTAGE_V

        # Do not simulate any household base load. The Fronius meter model
        # must expose only the signed grid exchange generated by the
        # EVCC/ÖkoFEN calculation.
        grid_power_w = -power
        load_power_w = 0.0
        pv_power_w = max(0.0, load_power_w - grid_power_w)

        now = datetime.now().astimezone()
        if self._fronius_energy_day != now.date():
            self._fronius_energy_day_wh = 0.0
            self._fronius_energy_day = now.date()
        if self._fronius_energy_year != now.year:
            self._fronius_energy_year_wh = 0.0
            self._fronius_energy_year = now.year

        if self._last_energy_update is not None:
            elapsed = max(0.0, (now - self._last_energy_update).total_seconds())
            elapsed = min(elapsed, UPDATE_INTERVAL.total_seconds() * 2)
            energy_delta = abs(power) * elapsed / 360000.0
            if power > 0.0:
                self._fwd_energy_counter += energy_delta
            elif power < 0.0:
                self._rvs_energy_counter += energy_delta
            pv_energy_delta_wh = pv_power_w * elapsed / 3600.0
            self._fronius_energy_day_wh += pv_energy_delta_wh
            self._fronius_energy_year_wh += pv_energy_delta_wh
            self._fronius_energy_total_wh += pv_energy_delta_wh

        self._last_energy_update = now

        return {
            "U1": DEFAULT_VOLTAGE_V,
            "U2": DEFAULT_VOLTAGE_V,
            "U3": DEFAULT_VOLTAGE_V,
            "I1": current_l1,
            "I2": 0.0,
            "I3": 0.0,
            "P": power,
            "p1": power,
            "p2": 0.0,
            "p3": 0.0,
            "heater_status": "C" if self._is_heating() else "B",
            "energy_import_kwh": self._rvs_energy_counter / 10.0,
            "energy_export_kwh": self._fwd_energy_counter / 10.0,
            "fronius_pv_power_w": pv_power_w,
            "fronius_load_power_w": load_power_w,
            "fronius_energy_day_wh": self._fronius_energy_day_wh,
            "fronius_energy_year_wh": self._fronius_energy_year_wh,
            "fronius_energy_total_wh": self._fronius_energy_total_wh,
            "fwdEn": self._fwd_energy_counter,
            "rvsEn": self._rvs_energy_counter,
            "timestamp": now.isoformat(),
        }

    async def _async_refresh_values(self) -> None:
        """Recalculate measurements and notify all entities."""
        self.async_set_updated_data(await self._async_update_data())

    async def async_set_heater_target_current(self, current_a: float) -> None:
        """Update EVCC's requested current in amperes."""
        self.heater_target_current_a = min(
            DEFAULT_HEATER_MAX_CURRENT_A, max(0.0, float(current_a))
        )
        await self._async_refresh_values()

    async def async_set_additional_power_offset(self, offset_w: float) -> None:
        """Set the additional user-controlled power offset in watts."""
        self.additional_power_offset_w = min(10000.0, max(-10000.0, float(offset_w)))
        await self._async_refresh_values()

    async def async_set_heater_enabled(self, enabled: bool) -> None:
        """Enable or disable the heater output without losing the EVCC target."""
        self.heater_enabled = enabled
        await self._async_refresh_values()
