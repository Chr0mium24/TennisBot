from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_calibrate_run_solves_captured_mono_session(tmp_path: Path) -> None:
    session_dir = tmp_path / "checkerboard_session"
    run_dir = tmp_path / "calibration_run"
    assert (
        main(
            [
                "capture",
                "passive",
                "--config",
                "configs/default_checkerboard_capture.yaml",
                "--output",
                str(session_dir),
                "--views",
                "4",
                "--dry-run",
            ]
        )
        == 0
    )

    exit_code = main(["calibrate", "run", "--session", str(session_dir), "--output", str(run_dir)])

    assert exit_code == 0
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    calibration = json.loads((run_dir / "calibration.json").read_text(encoding="utf-8"))
    observations = json.loads((run_dir / "observations.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "ready"
    assert manifest["method"] == "checkerboard.mono.opencv"
    assert calibration["status"] == "ready"
    assert observations["views"][0]["accepted"] is True
    assert (run_dir / "summary.md").exists()


def test_compare_mono_and_stereo_wrap_experiment_runner(tmp_path: Path) -> None:
    mono_dir = tmp_path / "mono_compare"
    stereo_dir = tmp_path / "stereo_compare"

    assert (
        main(
            [
                "compare",
                "mono",
                "--config",
                "experiments/definitions/synthetic_mono_smoke.yaml",
                "--output",
                str(mono_dir),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "compare",
                "stereo",
                "--config",
                "experiments/definitions/synthetic_stereo_smoke.yaml",
                "--output",
                str(stereo_dir),
            ]
        )
        == 0
    )

    mono_result = json.loads((mono_dir / "result.json").read_text(encoding="utf-8"))
    stereo_result = json.loads((stereo_dir / "result.json").read_text(encoding="utf-8"))
    assert mono_result["dataset"]["topology"] == "mono"
    assert stereo_result["dataset"]["topology"] == "stereo"
    assert (mono_dir / "review.html").exists()
    assert (stereo_dir / "prediction.json").exists()
