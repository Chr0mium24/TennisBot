from __future__ import annotations

from pathlib import Path

import pytest

from camera_calib_lab.io.yaml_io import read_yaml
from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry
from camera_calib_lab.registries.targets import target_registry


CAPTURE_CONFIGS = tuple(sorted(Path("configs").glob("default_*_capture.yaml")))


@pytest.mark.parametrize("config_path", CAPTURE_CONFIGS)
def test_default_capture_configs_reference_registered_plugins_and_valid_cameras(config_path: Path) -> None:
    load_builtin_plugins()
    payload = read_yaml(config_path)

    assert payload["schema_version"] == 1
    capture = payload["capture"]
    outputs = payload["outputs"]
    assert isinstance(capture, dict)
    assert isinstance(outputs, dict)
    assert outputs["root"].startswith("captures/local/")

    topology = capture["topology"]
    assert topology in {"mono", "stereo"}
    if topology == "mono":
        target = target_registry.get(capture["target"])
        detector = detector_registry.get(capture["detector"])
        method = method_registry.get(capture["method"])
        assert method.topology == "mono"
        assert method.target_id == target.id
        assert method.detector_id == detector.id
        assert target.target_type in detector.target_types
        assert_valid_camera(capture["camera"])
    else:
        assert "target" not in capture
        assert "detector" not in capture
        assert "method" not in capture
        assert_valid_camera(capture["left_camera"])
        assert_valid_camera(capture["right_camera"])


def assert_valid_camera(camera: object) -> None:
    assert isinstance(camera, dict)
    assert isinstance(camera["camera_id"], str)
    assert camera["camera_id"]
    assert int(camera["width_px"]) > 0
    assert int(camera["height_px"]) > 0
    assert float(camera["fps"]) > 0.0
