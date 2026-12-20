"""Test setup that imports protocol modules without installing Home Assistant."""

from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT_PATH = ROOT / "custom_components" / "voltoplus"

# The protocol builders only need HomeAssistant as a type annotation. Avoid
# pulling the full Home Assistant runtime into this focused unit-test suite.
homeassistant = types.ModuleType("homeassistant")
homeassistant.__path__ = []
core = types.ModuleType("homeassistant.core")


class HomeAssistant:  # noqa: D101
    pass


core.HomeAssistant = HomeAssistant
sys.modules.setdefault("homeassistant", homeassistant)
sys.modules.setdefault("homeassistant.core", core)

# Bypass the integration package __init__, which intentionally imports HA
# platform/runtime modules. Python can still resolve the component submodules.
custom_components = sys.modules.setdefault(
    "custom_components", types.ModuleType("custom_components")
)
custom_components.__path__ = [str(ROOT / "custom_components")]
component = types.ModuleType("custom_components.voltoplus")
component.__path__ = [str(COMPONENT_PATH)]
component.__package__ = "custom_components.voltoplus"
sys.modules["custom_components.voltoplus"] = component


# The coordinator's calculation tests need only a minimal DataUpdateCoordinator
# implementation; the production integration remains tested by Home Assistant CI.
helpers = types.ModuleType("homeassistant.helpers")
helpers.__path__ = []
update_coordinator = types.ModuleType("homeassistant.helpers.update_coordinator")


class DataUpdateCoordinator:  # noqa: D101
    @classmethod
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, hass, **kwargs):
        self.hass = hass
        self.data = None

    def async_set_updated_data(self, data):
        self.data = data


update_coordinator.DataUpdateCoordinator = DataUpdateCoordinator
sys.modules.setdefault("homeassistant.helpers", helpers)
sys.modules.setdefault(
    "homeassistant.helpers.update_coordinator", update_coordinator
)
