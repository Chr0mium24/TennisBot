from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_rendered_passive_mono_experiment_uses_detectors(tmp_path: Path) -> None:
    output_dir = tmp_path / "rendered_passive_mono_smoke"

    exit_code = main(
        [
            "experiment",
            "run",
            "--config",
            "experiments/definitions/rendered_passive_mono_smoke.yaml",
            "--output",
            str(output_dir),
        ]
    )

    assert exit_code == 0
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "ready"
    rows = result["metrics"]["method_rows"]
    assert {row["method"] for row in rows} == {"checkerboard.mono.opencv", "charuco.mono.opencv"}
    assert all(row["metrics"]["detection_success_rate"] == 1.0 for row in rows)
    assert all(row["metrics"]["gt_focal_relative_error"] < 0.6 for row in rows)
    assert all(row["metrics"]["gt_principal_point_error_px"] < 100.0 for row in rows)
    assert (output_dir / "artifacts" / "rendered_views" / "checkerboard_mono_opencv" / "view001.png").exists()
    assert (output_dir / "artifacts" / "charuco_mono_opencv_observations.json").exists()
    render_ground_truth = json.loads(
        (output_dir / "artifacts" / "checkerboard_mono_opencv_render_ground_truth.json").read_text(encoding="utf-8")
    )
    assert render_ground_truth["render_model"] == "pinhole_camera_plane_projection"
    assert len(render_ground_truth["frames"]) == 8
