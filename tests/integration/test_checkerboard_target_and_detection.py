from __future__ import annotations

import json
from pathlib import Path

import cv2

from camera_calib_lab.cli import main
from camera_calib_lab.contracts.camera import CameraSpec
from camera_calib_lab.contracts.session import CaptureSession, FrameSet
from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.targets import target_registry


def test_cli_generates_checkerboard_target_image(tmp_path: Path) -> None:
    output = tmp_path / "checkerboard.png"

    exit_code = main(
        [
            "target",
            "generate",
            "--target",
            "checkerboard.board",
            "--output",
            str(output),
            "--square-px",
            "60",
            "--margin-px",
            "30",
        ]
    )

    assert exit_code == 0
    assert output.exists()
    assert cv2.imread(str(output), cv2.IMREAD_GRAYSCALE) is not None
    metadata = json.loads(output.with_suffix(".png.json").read_text(encoding="utf-8"))
    assert metadata["target"]["target_type"] == "checkerboard"
    assert metadata["square_px"] == 60


def test_checkerboard_detector_outputs_observation_set(tmp_path: Path) -> None:
    load_builtin_plugins()
    target = target_registry.get("checkerboard.board")
    detector = detector_registry.get("checkerboard.opencv")
    output = tmp_path / "checkerboard.png"
    assert main(
        [
            "target",
            "generate",
            "--target",
            "checkerboard.board",
            "--output",
            str(output),
            "--square-px",
            "70",
            "--margin-px",
            "30",
        ]
    ) == 0

    metadata = json.loads(output.with_suffix(".png.json").read_text(encoding="utf-8"))
    width, height = metadata["image_size_px"]
    session = CaptureSession(
        session_id="checkerboard_detect_smoke",
        topology="mono",
        target=target.default_spec(),
        camera=CameraSpec(camera_id="cam1", width_px=width, height_px=height),
        frames=(
            FrameSet(
                view_id="view001",
                camera_id="cam1",
                frame_paths=(output,),
                frame_role="passive",
            ),
        ),
    )

    observations = detector.detect(session)

    assert observations.image_size == (width, height)
    assert len(observations.views) == 1
    assert observations.views[0].accepted is True
    assert len(observations.views[0].image_points) == 54
    assert len(observations.views[0].object_points) == 54
