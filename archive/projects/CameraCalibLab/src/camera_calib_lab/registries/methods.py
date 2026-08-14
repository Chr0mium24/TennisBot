from __future__ import annotations

from camera_calib_lab.methods.base import MethodPlugin
from camera_calib_lab.registries.base import PluginRegistry

method_registry: PluginRegistry[MethodPlugin] = PluginRegistry("method")


def register_method(plugin: MethodPlugin) -> MethodPlugin:
    return method_registry.register(plugin)
