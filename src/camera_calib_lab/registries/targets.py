from __future__ import annotations

from camera_calib_lab.registries.base import PluginRegistry
from camera_calib_lab.targets.base import TargetPlugin

target_registry: PluginRegistry[TargetPlugin] = PluginRegistry("target")


def register_target(plugin: TargetPlugin) -> TargetPlugin:
    return target_registry.register(plugin)
