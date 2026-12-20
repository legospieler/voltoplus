"""Constants for the VoltoPlus integration."""

from datetime import timedelta

DOMAIN = "voltoplus"
PLATFORMS = ["binary_sensor", "number", "sensor", "switch"]

CONF_BIND_ADDRESS = "bind_address"
CONF_PORT = "port"
CONF_POWER2HEAT_POWER_ENTITY = "power2heat_power_entity"
CONF_POWER_OFFSET_ENTITY = "power_offset_entity"

DEFAULT_BIND_ADDRESS = "0.0.0.0"
DEFAULT_PORT = 80
DEFAULT_MODBUS_PORT = 502
DEFAULT_VOLTAGE_V = 230.0
DEFAULT_HEATER_MAX_CURRENT_A = 13.0
# EVCC supplies the total current shared across all three phases. Convert it
# to total power using one phase voltage; the coordinator then reports one
# third of the total current and power on each phase.
HEATER_POWER_PER_AMP_W = DEFAULT_VOLTAGE_V
UPDATE_INTERVAL = timedelta(seconds=5)

API_VALUES_PATH = "/api/v1/values"
API_HEALTH_PATH = "/health"
