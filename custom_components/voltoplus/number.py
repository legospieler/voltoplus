"""Number platform."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfElectricCurrent, UnitOfPower
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DEFAULT_HEATER_MAX_CURRENT_A, DOMAIN
from .entity import VoltoPlusEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up EVCC current and the additional power offset controls."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities(
        [
            VoltoPlusHeaterTargetCurrentNumber(coordinator, entry.entry_id),
            VoltoPlusAdditionalPowerOffsetNumber(coordinator, entry.entry_id),
        ]
    )


class VoltoPlusHeaterTargetCurrentNumber(VoltoPlusEntity, NumberEntity):
    """Three-phase heater target current expected by EVCC."""

    _attr_native_min_value = 0
    _attr_native_max_value = DEFAULT_HEATER_MAX_CURRENT_A
    _attr_native_step = 0.1
    _attr_suggested_display_precision = 1
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_mode = NumberMode.BOX
    _attr_translation_key = "heater_max_current"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "voltoplus_heater_max_current")
        self._attr_unique_id = f"{entry_id}_heater_max_current"

    @property
    def native_value(self) -> float:
        """Return EVCC's requested current in amperes."""
        return self.coordinator.heater_target_current_a

    async def async_set_native_value(self, value: float) -> None:
        """Apply EVCC's requested current in amperes."""
        await self.coordinator.async_set_heater_target_current(value)


class VoltoPlusAdditionalPowerOffsetNumber(RestoreEntity, VoltoPlusEntity, NumberEntity):
    """User-adjustable additional offset added to the simulated surplus."""

    _attr_native_min_value = -10000
    _attr_native_max_value = 10000
    _attr_native_step = 1
    _attr_suggested_display_precision = 0
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_mode = NumberMode.BOX
    _attr_translation_key = "additional_power_offset"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "voltoplus_additional_power_offset")
        self._attr_unique_id = f"{entry_id}_additional_power_offset"

    @property
    def native_value(self) -> float:
        """Return the additional offset in watts."""
        return self.coordinator.additional_power_offset_w

    async def async_added_to_hass(self) -> None:
        """Restore the previously selected offset after a restart."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            try:
                restored_value = float(last_state.state)
            except (TypeError, ValueError):
                return
            await self.coordinator.async_set_additional_power_offset(restored_value)

    async def async_set_native_value(self, value: float) -> None:
        """Apply the additional offset in watts."""
        await self.coordinator.async_set_additional_power_offset(value)
