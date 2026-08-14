from __future__ import annotations

from camera_calib_lab.comparison.base import MetricPlugin
from camera_calib_lab.registries.base import PluginRegistry

metric_registry: PluginRegistry[MetricPlugin] = PluginRegistry("metric")


def register_metric(plugin: MetricPlugin) -> MetricPlugin:
    return metric_registry.register(plugin)
