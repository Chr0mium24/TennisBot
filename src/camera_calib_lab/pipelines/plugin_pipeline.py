from __future__ import annotations

from typing import Any

from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry
from camera_calib_lab.registries.metrics import metric_registry
from camera_calib_lab.registries.simulators import simulator_registry
from camera_calib_lab.registries.solvers import solver_registry
from camera_calib_lab.registries.targets import target_registry


PIPELINE = "plugins"


def builtin_plugin_registry_manifest() -> dict[str, Any]:
    load_builtin_plugins()
    return {
        "targets": target_registry.ids(),
        "detectors": detector_registry.ids(),
        "solvers": solver_registry.ids(),
        "methods": method_registry.ids(),
        "metrics": metric_registry.ids(),
        "simulators": simulator_registry.ids(),
    }
