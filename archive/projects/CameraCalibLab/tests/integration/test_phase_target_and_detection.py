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


def test_cli_generates_phase_target_assets(tmp_path: Path, capsys) -> None:
    output_dir = tmp_path / "phase_assets"

    exit_code = main(
        [
            "target",
            "generate",
            "--target",
            "phase.screen",
            "--output",
            str(output_dir),
            "--width",
            "640",
            "--height",
            "360",
        ]
    )

    assert exit_code == 0
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["target"]["target_type"] == "phase_screen"
    assert manifest["image_size_px"] == [640, 360]
    assert len(manifest["frames"]) == 16
    assert (output_dir / "display.html").exists()
    assert cv2.imread(str(output_dir / "frames" / "phase_00.png"), cv2.IMREAD_GRAYSCALE) is not None

    capsys.readouterr()
    assert main(["target", "inspect", "--path", str(output_dir)]) == 0
    inspected = json.loads(capsys.readouterr().out)
    assert inspected["artifact"]["kind"] == "phase_assets"
    assert inspected["artifact"]["target_id"] == "phase.screen"
    assert inspected["artifact"]["frame_count"] == 16


def test_target_inspect_reads_phase_manifest_json(tmp_path: Path, capsys) -> None:
    output_dir = tmp_path / "phase_assets"
    assert main(["target", "generate", "--target", "phase.screen", "--output", str(output_dir), "--width", "320", "--height", "180"]) == 0
    capsys.readouterr()

    assert main(["target", "inspect", "--path", str(output_dir / "manifest.json")]) == 0

    inspected = json.loads(capsys.readouterr().out)
    assert inspected["artifact"]["metadata_path"].endswith("manifest.json")
    assert inspected["artifact"]["image_size_px"] == [320, 180]
    assert inspected["artifact"]["target_type"] == "phase_screen"


def test_phase_detector_outputs_observation_set(tmp_path: Path) -> None:
    load_builtin_plugins()
    target = target_registry.get("phase.screen")
    detector = detector_registry.get("phase.multifrequency_decode")
    output_dir = tmp_path / "phase_assets"
    assert main(["target", "generate", "--target", "phase.screen", "--output", str(output_dir), "--width", "640", "--height", "360"]) == 0
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    frame_paths = tuple(output_dir / frame["path"] for frame in manifest["frames"])

    session = CaptureSession(
        session_id="phase_detect_smoke",
        topology="mono",
        target=target.default_spec(),
        camera=CameraSpec(camera_id="cam1", width_px=640, height_px=360),
        frames=(
            FrameSet(
                view_id="view001",
                camera_id="cam1",
                frame_paths=frame_paths,
                frame_role="phase_sequence",
                metadata={"phase_manifest": str(output_dir / "manifest.json")},
            ),
        ),
        source="synthetic",
    )

    observations = detector.detect(session)

    assert observations.image_size == (640, 360)
    assert len(observations.views) == 1
    assert observations.views[0].accepted is True
    assert len(observations.views[0].image_points) == 24
    assert len(observations.views[0].object_points) == 24
    assert observations.views[0].quality["max_decode_error_px"] <= 1.0
    assert len(observations.views[0].quality["control_point_diagnostics"]) == 24


def test_phase_debug_cli_writes_overlay_artifacts(tmp_path: Path) -> None:
    load_builtin_plugins()
    target = target_registry.get("phase.screen")
    output_dir = tmp_path / "phase_assets"
    assert main(["target", "generate", "--target", "phase.screen", "--output", str(output_dir), "--width", "320", "--height", "180"]) == 0
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    frame_paths = tuple(output_dir / frame["path"] for frame in manifest["frames"])
    session_dir = tmp_path / "session"
    session_dir.mkdir()
    session = CaptureSession(
        session_id="phase_debug_smoke",
        topology="mono",
        target=target.default_spec(),
        camera=CameraSpec(camera_id="cam1", width_px=320, height_px=180),
        frames=(
            FrameSet(
                view_id="view001",
                camera_id="cam1",
                frame_paths=frame_paths,
                frame_role="phase_sequence",
                metadata={"phase_manifest": str(output_dir / "manifest.json")},
            ),
        ),
        source="synthetic",
    )
    (session_dir / "session.json").write_text(json.dumps(session.to_json_dict(), indent=2, sort_keys=True), encoding="utf-8")
    debug_dir = tmp_path / "debug"

    exit_code = main(
        [
            "detect",
            "phase-debug",
            "--session",
            str(session_dir),
            "--method",
            "phase.mono.reprojection.strict",
            "--output",
            str(debug_dir),
        ]
    )

    assert exit_code == 0
    assert (debug_dir / "phase_debug.json").exists()
    assert (debug_dir / "cam1_view001_overlay.png").exists()
    assert (debug_dir / "cam1_view001_delta.png").exists()
