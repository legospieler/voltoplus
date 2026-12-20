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
    """Calculate balanced three-phase measurements from EVCC and ÖkoFEN."""

    def __init__(
        self,
        hass: HomeAssistant,
        power_offset_entity_id: str | None = None,
        power2heat_power_entity_id: str | None = None,
    ) -> None:
        self.heater_target_current_a = 0.0
        self.heater_enabled = True
        # Start above the last observed original VoltoPlus counters.
        # Values use the original protocol counter unit (0.1 kWh).
        self._fwd_energy_counter = 3358.0
        self._rvs_energy_counter = 541.0
        self._last_energy_update: datetime | None = None
        # Synthetic Fronius inverter production counters (Wh). These provide
        # plausible historical readings and continue accumulating from the
        # simulated PV power; they are intentionally independent of grid export.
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
        # The virtual surplus is EVCC's requested power plus the configured
        # offset. ÖkoFEN's measured Power2Heat consumption must be deducted so
        # the simulated grid feed-in only represents power still available.
        virtual_surplus = (
            target_power + self._get_power_offset() if target_current > 0.0 else 0.0
        )
        # The ÖkoFEN offset is a requested control point, not measured load.
        # Add it to EVCC's surplus, then subtract the actual Power2Heat output.
        # Clamp only the final simulated feed-in; never clamp the intermediate
        # EVCC-minus-consumption balance before adding the requested offset.
        power = max(0.0, virtual_surplus - self._get_power2heat_power())
        # EVCC current is the total three-phase current. The API exposes
        # per-phase currents, so divide the total simulated power by all
        # three phases and by the phase voltage.
        current = (
            0.0
            if power == 0.0
            else -power / (3.0 * DEFAULT_VOLTAGE_V)
        )

        # Model a small, steady household load while exporting. When importing,
        # the grid supplies the complete load. This gives the Fronius API a
        # balanced PV/load/grid picture without introducing a battery.
        grid_power_w = -power
        load_power_w = 500.0 if power > 0.0 else max(0.0, grid_power_w)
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
            # Do not invent energy for a long Home Assistant outage. Integrate
            # at most two normal coordinator intervals per update.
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
            "I1": current,
            "I2": current,
            "I3": current,
            "P": power,
            "p1": power / 3.0,
            "p2": power / 3.0,
            "p3": power / 3.0,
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
        """Update EVCC's requested three-phase current."""
        self.heater_target_current_a = min(
            DEFAULT_HEATER_MAX_CURRENT_A, max(0.0, float(current_a))
        )
        await self._async_refresh_values()

    async def async_set_heater_enabled(self, enabled: bool) -> None:
        """Enable or disable the heater output without losing the EVCC target."""
        self.heater_enabled = enabled
        await self._async_refresh_values()
