from __future__ import annotations

from camera_calib_lab.registries.base import PluginRegistry
from camera_calib_lab.simulation.base import SimulatorPlugin

simulator_registry: PluginRegistry[SimulatorPlugin] = PluginRegistry("simulator")


def register_simulator(plugin: SimulatorPlugin) -> SimulatorPlugin:
    return simulator_registry.register(plugin)
