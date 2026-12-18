"""Simulation coordinator."""

from __future__ import annotations

import logging
import random
from datetime import datetime, timezone

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    DEFAULT_POWER_W,
    DEFAULT_VARIATION_PERCENT,
    DEFAULT_VOLTAGE_V,
    DOMAIN,
    UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


class VoltoPlusCoordinator(DataUpdateCoordinator[dict]):
    """Generate coherent three-phase values for the simulator."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.enabled = True
        self.power_w = DEFAULT_POWER_W
        self.variation_percent = DEFAULT_VARIATION_PERCENT
        self.voltage_v = DEFAULT_VOLTAGE_V
        self.energy_import_kwh = 0.0
        self.energy_export_kwh = 0.0
        self._last_update: datetime | None = None
        self._last_power_w = 0.0
        super().__init__(
            hass, logger=_LOGGER, name=DOMAIN, update_interval=UPDATE_INTERVAL
        )

    async def _async_update_data(self) -> dict:
        """Calculate current simulated measurements and energy totals."""
        now = datetime.now(timezone.utc)
        factor = 1 + random.uniform(
            -self.variation_percent / 100, self.variation_percent / 100
        )
        power = self.power_w * factor if self.enabled else 0.0

        # Account for the interval using the previous output value.
        if self._last_update is not None:
            elapsed_hours = max(
                0.0, (now - self._last_update).total_seconds() / 3600
            )
            if self._last_power_w < 0:
                self.energy_import_kwh += abs(self._last_power_w) * elapsed_hours / 1000
            elif self._last_power_w > 0:
                self.energy_export_kwh += self._last_power_w * elapsed_hours / 1000

        self._last_update = now
        self._last_power_w = power

        current = abs(power) / (3 * self.voltage_v) if self.voltage_v else 0.0
        return {
            "U1": self.voltage_v,
            "U2": self.voltage_v,
            "U3": self.voltage_v,
            "I1": current,
            "I2": current,
            "I3": current,
            "P": round(power, 1),
            "energy_import_kwh": self.energy_import_kwh,
            "energy_export_kwh": self.energy_export_kwh,
            "enabled": self.enabled,
            "timestamp": now.isoformat(),
        }

    async def async_set_power(self, power_w: float) -> None:
        """Set simulated signed active power."""
        self.power_w = power_w
        self.async_set_updated_data(await self._async_update_data())

    async def async_set_variation(self, variation_percent: float) -> None:
        """Set the random variation in percent."""
        self.variation_percent = variation_percent
        self.async_set_updated_data(await self._async_update_data())

    async def async_set_enabled(self, enabled: bool) -> None:
        """Enable or disable simulated measurements."""
        self.enabled = enabled
        self.async_set_updated_data(await self._async_update_data())
