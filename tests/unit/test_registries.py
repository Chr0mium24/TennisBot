from __future__ import annotations

import pytest

from camera_calib_lab.registries.base import PluginRegistry
from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry
from camera_calib_lab.registries.metrics import metric_registry
from camera_calib_lab.registries.solvers import solver_registry
from camera_calib_lab.registries.targets import target_registry


class DummyPlugin:
    id = "dummy"
    name = "Dummy"


def test_registry_rejects_duplicate_ids() -> None:
    registry: PluginRegistry[DummyPlugin] = PluginRegistry("dummy")
    registry.register(DummyPlugin())

    with pytest.raises(ValueError, match="duplicate dummy plugin id"):
        registry.register(DummyPlugin())


def test_builtin_plugins_register_expected_ids() -> None:
    load_builtin_plugins()

    assert "checkerboard.board" in target_registry.ids()
    assert "charuco.board" in target_registry.ids()
    assert "phase.screen" in target_registry.ids()
    assert "charuco.opencv" in detector_registry.ids()
    assert "phase.multifrequency_decode.relaxed" in detector_registry.ids()
    assert "mono.opencv_intrinsics" in solver_registry.ids()
    assert "stereo.opencv_extrinsics" in solver_registry.ids()
    assert "charuco.mono.opencv" in method_registry.ids()
    assert "phase.stereo.reprojection.strict" in method_registry.ids()
    assert "phase.mono.reprojection.relaxed" in method_registry.ids()
    assert "validation_rms_px" in metric_registry.ids()


def test_method_plugins_reference_existing_components() -> None:
    load_builtin_plugins()

    for method in method_registry.values():
        target_registry.get(method.target_id)
        detector_registry.get(method.detector_id)
        solver_registry.get(method.solver_id)
        for metric_id in method.metric_ids:
            metric_registry.get(metric_id)
