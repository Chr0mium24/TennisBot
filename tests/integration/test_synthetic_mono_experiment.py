from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_synthetic_mono_experiment_writes_standard_artifacts(tmp_path: Path) -> None:
    output_dir = tmp_path / "synthetic_mono_smoke"

    exit_code = main(
        [
            "experiment",
            "run",
            "--config",
            "experiments/definitions/synthetic_mono_smoke.yaml",
            "--output",
            str(output_dir),
        ]
    )

    assert exit_code == 0
    assert (output_dir / "config.yaml").exists()
    assert (output_dir / "manifest.json").exists()
    assert (output_dir / "result.json").exists()
    assert (output_dir / "summary.md").exists()
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "ready"
    assert result["recommendation"] in {"checkerboard.mono.opencv", "charuco.mono.opencv"}
    assert result["rankings"]
    artifact_names = {path.name for path in (output_dir / "artifacts").iterdir()}
    assert "checkerboard_mono_opencv_observations.json" in artifact_names
    assert "charuco_mono_opencv_calibration.json" in artifact_names
