"""Coordinator for EVCC-driven VoltoPlus measurements."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DEFAULT_VOLTAGE_V, DOMAIN, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)


class VoltoPlusCoordinator(DataUpdateCoordinator[dict]):
    """Calculate balanced three-phase measurements from EVCC and ÖkoFEN."""

    def __init__(
        self, hass: HomeAssistant, power_offset_entity_id: str | None = None
    ) -> None:
        self.heater_target_power_w = 0.0
        self.power_offset_entity_id = power_offset_entity_id
        super().__init__(
            hass, logger=_LOGGER, name=DOMAIN, update_interval=UPDATE_INTERVAL
        )

    def _get_power_offset(self) -> float:
        """Read the selected ÖkoFEN offset sensor in watts."""
        if not self.power_offset_entity_id:
            return 0.0

        state = self.hass.states.get(self.power_offset_entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return 0.0

        try:
            return float(state.state)
        except (TypeError, ValueError):
            _LOGGER.warning(
                "Invalid power offset from %s: %s",
                self.power_offset_entity_id,
                state.state,
            )
            return 0.0

    async def _async_update_data(self) -> dict:
        """Calculate the values exposed through the VoltoPlus HTTP API."""
        power = max(
            0.0,
            float(self.heater_target_power_w) + self._get_power_offset(),
        )
        current = -power / (3 * DEFAULT_VOLTAGE_V)

        return {
            "U1": DEFAULT_VOLTAGE_V,
            "U2": DEFAULT_VOLTAGE_V,
            "U3": DEFAULT_VOLTAGE_V,
            "I1": current,
            "I2": current,
            "I3": current,
            "P": power,
            "energy_import_kwh": 0.0,
            "energy_export_kwh": 0.0,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    async def async_set_heater_target_power(self, power_w: float) -> None:
        """Update the power target written by EVCC."""
        self.heater_target_power_w = max(0.0, float(power_w))
        self.async_set_updated_data(await self._async_update_data())
