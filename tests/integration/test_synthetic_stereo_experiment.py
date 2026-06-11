from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_synthetic_stereo_experiment_writes_standard_artifacts(tmp_path: Path) -> None:
    output_dir = tmp_path / "synthetic_stereo_smoke"

    exit_code = main(
        [
            "experiment",
            "run",
            "--config",
            "experiments/definitions/synthetic_stereo_smoke.yaml",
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
    assert result["recommendation"] in {"charuco.stereo.opencv", "phase.stereo.reprojection.strict"}
    assert result["rankings"][0]["primary_metric"] == "rectification_y_p95_px"
    for row in result["metrics"]["method_rows"]:
        assert row["metrics"]["epipolar_rms_px"] is not None
        assert row["metrics"]["rectification_y_p95_px"] is not None
    artifact_names = {path.name for path in (output_dir / "artifacts").iterdir()}
    assert "charuco_stereo_opencv_observations.json" in artifact_names
    assert "phase_stereo_reprojection_strict_calibration.json" in artifact_names
