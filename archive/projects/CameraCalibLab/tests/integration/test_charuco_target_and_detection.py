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


def test_cli_generates_charuco_target_image(tmp_path: Path) -> None:
    output = tmp_path / "charuco.png"

    exit_code = main(
        [
            "target",
            "generate",
            "--target",
            "charuco.board",
            "--output",
            str(output),
            "--width",
            "900",
            "--height",
            "700",
        ]
    )

    assert exit_code == 0
    assert output.exists()
    assert cv2.imread(str(output), cv2.IMREAD_GRAYSCALE) is not None
    metadata = json.loads(output.with_suffix(".png.json").read_text(encoding="utf-8"))
    assert metadata["target"]["target_type"] == "charuco"
    assert metadata["image_size_px"] == [900, 700]


def test_charuco_detector_outputs_observation_set(tmp_path: Path) -> None:
    load_builtin_plugins()
    target = target_registry.get("charuco.board")
    detector = detector_registry.get("charuco.opencv")
    output = tmp_path / "charuco.png"
    assert main(["target", "generate", "--output", str(output), "--width", "900", "--height", "700"]) == 0

    session = CaptureSession(
        session_id="charuco_detect_smoke",
        topology="mono",
        target=target.default_spec(),
        camera=CameraSpec(camera_id="cam1", width_px=900, height_px=700),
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

    assert observations.image_size == (900, 700)
    assert len(observations.views) == 1
    assert observations.views[0].accepted is True
    assert len(observations.views[0].image_points) >= 6
    assert len(observations.views[0].object_points) == len(observations.views[0].image_points)
