"""Constants for the VoltoPlus simulator."""

from datetime import timedelta

DOMAIN = "voltoplus"
PLATFORMS = ["sensor", "number", "switch"]

CONF_BIND_ADDRESS = "bind_address"
CONF_PORT = "port"
CONF_HEATER_POWER_ENTITY = "heater_power_entity"
CONF_HEATER_OFFSET_ENTITY = "heater_offset_entity"

DEFAULT_BIND_ADDRESS = "0.0.0.0"
DEFAULT_PORT = 80
DEFAULT_HEATER_POWER_ENTITY = "sensor.keller_pellematic_smart_pv_power2heat_pwr_out"
DEFAULT_HEATER_OFFSET_ENTITY = "sensor.keller_pellematic_smart_pv_leistungsoffset"
DEFAULT_POWER_W = 2500.0
DEFAULT_VOLTAGE_V = 230.0
DEFAULT_VARIATION_PERCENT = 5.0
UPDATE_INTERVAL = timedelta(seconds=5)

API_VALUES_PATH = "/api/v1/values"
API_HEALTH_PATH = "/health"
