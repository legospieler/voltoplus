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
    """Generate automatic or independently configurable three-phase values."""

    def __init__(
        self,
        hass: HomeAssistant,
        heater_power_entity_id: str | None = None,
        heater_offset_entity_id: str | None = None,
    ) -> None:
        self.hass = hass
        self.heater_power_entity_id = heater_power_entity_id
        self.heater_offset_entity_id = heater_offset_entity_id
        self.heater_target_power_w = 0.0
        self.enabled = True
        self.manual_mode = False
        self.power_w = DEFAULT_POWER_W
        self.variation_percent = DEFAULT_VARIATION_PERCENT
        self.voltage_v = DEFAULT_VOLTAGE_V
        self.manual_values = {
            "U1": DEFAULT_VOLTAGE_V,
            "U2": DEFAULT_VOLTAGE_V,
            "U3": DEFAULT_VOLTAGE_V,
            "I1": 0.0,
            "I2": 0.0,
            "I3": 0.0,
            "P": DEFAULT_POWER_W,
        }
        self.energy_import_kwh = 0.0
        self.energy_export_kwh = 0.0
        self._last_update: datetime | None = None
        self._last_power_w = 0.0
        super().__init__(
            hass, logger=_LOGGER, name=DOMAIN, update_interval=UPDATE_INTERVAL
        )

    def _read_source_power(self, entity_id: str | None) -> float | None:
        """Read a power value directly from a configured Home Assistant entity."""
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        try:
            return float(state.state)
        except (TypeError, ValueError):
            _LOGGER.warning("Invalid power value from %s: %s", entity_id, state.state)
            return None

    async def _async_update_data(self) -> dict:
        """Calculate simulated measurements and read live ÖkoFEN feedback."""
        now = datetime.now(timezone.utc)
        heater_actual_power = self._read_source_power(self.heater_power_entity_id)
        heater_offset = self._read_source_power(self.heater_offset_entity_id)

        if self.manual_mode:
            values = dict(self.manual_values)
            power = float(values["P"]) if self.enabled else 0.0
            if not self.enabled:
                values.update({"I1": 0.0, "I2": 0.0, "I3": 0.0})
        else:
            factor = 1 + random.uniform(
                -self.variation_percent / 100, self.variation_percent / 100
            )
            power = self.power_w * factor if self.enabled else 0.0
            # Phase-current direction is not confirmed by the available
            # local protocol captures; report magnitudes independently.
            current = abs(power) / (3 * self.voltage_v) if self.voltage_v else 0.0
            values = {
                "U1": self.voltage_v,
                "U2": self.voltage_v,
                "U3": self.voltage_v,
                "I1": current,
                "I2": current,
                "I3": current,
                "P": round(power, 1),
            }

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
        return {
            **values,
            "energy_import_kwh": self.energy_import_kwh,
            "energy_export_kwh": self.energy_export_kwh,
            "heater_target_power_w": self.heater_target_power_w,
            "heater_actual_power_w": heater_actual_power,
            "heater_offset_w": heater_offset,
            "enabled": self.enabled,
            "manual_mode": self.manual_mode,
            "timestamp": now.isoformat(),
        }

    async def _async_publish(self) -> None:
        """Recalculate and publish values immediately after a setting changes."""
        self.async_set_updated_data(await self._async_update_data())

    async def async_set_power(self, power_w: float) -> None:
        """Set power setpoint, or manual active power in manual mode."""
        self.power_w = power_w
        self.manual_values["P"] = power_w
        await self._async_publish()

    async def async_set_heater_target_power(self, power_w: float) -> None:
        """Store the heating power target written by EVCC."""
        self.heater_target_power_w = power_w
        await self._async_publish()

    async def async_set_measurement(self, key: str, value: float) -> None:
        """Set one manual phase measurement without deriving other values."""
        if key not in self.manual_values:
            raise ValueError(f"Unsupported measurement: {key}")
        self.manual_values[key] = value
        await self._async_publish()

    async def async_set_manual_mode(self, enabled: bool) -> None:
        """Switch between generated values and independent manual measurements."""
        self.manual_mode = enabled
        await self._async_publish()

    async def async_set_variation(self, variation_percent: float) -> None:
        """Set the random variation in automatic mode."""
        self.variation_percent = variation_percent
        await self._async_publish()

    async def async_set_enabled(self, enabled: bool) -> None:
        """Enable or disable simulated output."""
        self.enabled = enabled
        await self._async_publish()
