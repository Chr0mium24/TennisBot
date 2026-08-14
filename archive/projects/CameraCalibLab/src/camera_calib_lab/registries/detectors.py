from __future__ import annotations

from camera_calib_lab.detection.base import DetectorPlugin
from camera_calib_lab.registries.base import PluginRegistry

detector_registry: PluginRegistry[DetectorPlugin] = PluginRegistry("detector")


def register_detector(plugin: DetectorPlugin) -> DetectorPlugin:
    return detector_registry.register(plugin)
