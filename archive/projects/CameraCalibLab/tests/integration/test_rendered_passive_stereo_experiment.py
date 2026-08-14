from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_rendered_passive_stereo_experiment_uses_detectors(tmp_path: Path) -> None:
    output_dir = tmp_path / "rendered_passive_stereo_smoke"

    exit_code = main(
        [
            "experiment",
            "run",
            "--config",
            "experiments/definitions/rendered_passive_stereo_smoke.yaml",
            "--output",
            str(output_dir),
        ]
    )

    assert exit_code == 0
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "ready"
    rows = result["metrics"]["method_rows"]
    assert {row["method"] for row in rows} == {"checkerboard.stereo.opencv", "charuco.stereo.opencv"}
    assert all(row["metrics"]["detection_success_rate"] == 1.0 for row in rows)
    assert all(row["metrics"]["rectification_y_p95_px"] is not None for row in rows)
    assert all(row["metrics"]["gt_baseline_m"] == 0.12 for row in rows)
    assert all(row["metrics"]["gt_baseline_relative_error"] < 0.5 for row in rows)
    assert (output_dir / "artifacts" / "rendered_views" / "checkerboard_stereo_opencv" / "left" / "view001.png").exists()
    assert (output_dir / "artifacts" / "charuco_stereo_opencv_observations.json").exists()
    render_ground_truth = json.loads(
        (output_dir / "artifacts" / "checkerboard_stereo_opencv_render_ground_truth.json").read_text(encoding="utf-8")
    )
    assert render_ground_truth["render_model"] == "pinhole_stereo_plane_projection"
    assert len(render_ground_truth["frames"]) == 8
