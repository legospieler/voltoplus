"""Number platform."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, UnitOfElectricCurrent, UnitOfElectricPotential, UnitOfPower
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import VoltoPlusEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up number entities."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    entities = [
        VoltoPlusPowerNumber(coordinator, entry.entry_id),
        VoltoPlusHeaterTargetNumber(coordinator, entry.entry_id),
        VoltoPlusVariationNumber(coordinator, entry.entry_id),
    ]
    entities.extend(
        VoltoPlusMeasurementNumber(coordinator, entry.entry_id, key, name, unit, minimum, maximum, step)
        for key, name, unit, minimum, maximum, step in [
            ("U1", "manual_voltage_l1", UnitOfElectricPotential.VOLT, 0, 300, 0.1),
            ("U2", "manual_voltage_l2", UnitOfElectricPotential.VOLT, 0, 300, 0.1),
            ("U3", "manual_voltage_l3", UnitOfElectricPotential.VOLT, 0, 300, 0.1),
            ("I1", "manual_current_l1", UnitOfElectricCurrent.AMPERE, 0, 100, 0.01),
            ("I2", "manual_current_l2", UnitOfElectricCurrent.AMPERE, 0, 100, 0.01),
            ("I3", "manual_current_l3", UnitOfElectricCurrent.AMPERE, 0, 100, 0.01),
            ("P", "manual_active_power", UnitOfPower.WATT, -30000, 30000, 1),
        ]
    )
    async_add_entities(entities)


class VoltoPlusPowerNumber(VoltoPlusEntity, NumberEntity):
    """Signed active power setpoint for the simulated grid meter."""

    _attr_native_min_value = -30000
    _attr_native_max_value = 30000
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_mode = NumberMode.BOX
    _attr_translation_key = "power_setpoint"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_power_setpoint"

    @property
    def native_value(self):
        return self.coordinator.power_w

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_power(value)


class VoltoPlusHeaterTargetNumber(VoltoPlusEntity, NumberEntity):
    """Heating power target written by EVCC."""

    _attr_native_min_value = 0
    _attr_native_max_value = 9000
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_mode = NumberMode.BOX
    _attr_translation_key = "heater_target_power"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_heater_target_power"

    @property
    def native_value(self):
        return self.coordinator.heater_target_power_w

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_heater_target_power(value)


class VoltoPlusVariationNumber(VoltoPlusEntity, NumberEntity):
    """Random variation around the automatic power setpoint."""

    _attr_native_min_value = 0
    _attr_native_max_value = 20
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER
    _attr_translation_key = "variation"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_variation"

    @property
    def native_value(self):
        return self.coordinator.variation_percent

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_variation(value)


class VoltoPlusMeasurementNumber(VoltoPlusEntity, NumberEntity):
    """Independent manual voltage, current, or active power value."""

    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, entry_id, key, translation_key, unit, minimum, maximum, step):
        super().__init__(coordinator, entry_id)
        self._key = key
        self._attr_unique_id = f"{entry_id}_{translation_key}"
        self._attr_translation_key = translation_key
        self._attr_native_unit_of_measurement = unit
        self._attr_native_min_value = minimum
        self._attr_native_max_value = maximum
        self._attr_native_step = step

    @property
    def native_value(self):
        return self.coordinator.manual_values[self._key]

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_measurement(self._key, value)
