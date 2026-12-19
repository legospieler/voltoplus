"""Coordinator for EVCC-driven VoltoPlus measurements."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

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
        """Read ÖkoFEN Power2Heat feedback and normalize it to watts."""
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
            return max(0.0, power)
        if unit == "kW":
            return max(0.0, power * 1000)

        _LOGGER.warning(
            "Unsupported ÖkoFEN Power2Heat unit from %s: %s",
            self.power2heat_power_entity_id,
            unit,
        )
        return 0.0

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
        power = (
            target_power + self._get_power_offset() if target_current > 0.0 else 0.0
        )
        current = 0.0 if power == 0.0 else -power / HEATER_POWER_PER_AMP_W

        return {
            "U1": DEFAULT_VOLTAGE_V,
            "U2": DEFAULT_VOLTAGE_V,
            "U3": DEFAULT_VOLTAGE_V,
            "I1": current,
            "I2": current,
            "I3": current,
            "P": power,
            "heater_status": "C" if self._is_heating() else "B",
            "power2heat_power_w": self._get_power2heat_power(),
            "energy_import_kwh": 0.0,
            "energy_export_kwh": 0.0,
            "timestamp": datetime.now(timezone.utc).isoformat(),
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
