from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_rendered_phase_mono_experiment_writes_camera_rendered_session(tmp_path: Path) -> None:
    output_dir = tmp_path / "rendered_phase_mono"

    exit_code = main(
        [
            "experiment",
            "run",
            "--config",
            "experiments/definitions/rendered_phase_mono_smoke.yaml",
            "--output",
            str(output_dir),
        ]
    )

    assert exit_code == 0
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "ready"
    rows = {row["method"]: row for row in result["metrics"]["method_rows"]}
    assert set(rows) == {"phase.mono.reprojection.strict", "phase.mono.photometric_candidate_reprojection"}
    strict_metrics = rows["phase.mono.reprojection.strict"]["metrics"]
    photometric_metrics = rows["phase.mono.photometric_candidate_reprojection"]["metrics"]
    assert strict_metrics["detection_success_rate"] == 1.0
    assert strict_metrics["accepted_views"] == 6
    assert strict_metrics["validation_rms_px"] <= 1.0
    assert strict_metrics["decode_center_rms_px"] <= 1.0
    assert photometric_metrics["detection_success_rate"] == 1.0
    assert photometric_metrics["accepted_views"] == 6
    assert photometric_metrics["validation_rms_px"] <= strict_metrics["validation_rms_px"]

    artifact_dir = output_dir / "artifacts"
    session_dir = artifact_dir / "rendered_phase_sessions" / "phase_mono_reprojection_strict"
    assert (session_dir / "session.json").exists()
    assert (session_dir / "capture_manifest.json").exists()
    assert (session_dir / "render_ground_truth.json").exists()
    assert (session_dir / "cam1" / "view001" / "manifest.json").exists()
    assert (session_dir / "cam1" / "view001" / "phase_00.png").exists()
    assert (artifact_dir / "phase_mono_reprojection_strict_observations.json").exists()
    assert (artifact_dir / "phase_mono_reprojection_strict_calibration.json").exists()
    assert (artifact_dir / "phase_mono_reprojection_strict_render_ground_truth.json").exists()
    photometric_observations = json.loads(
        (artifact_dir / "phase_mono_photometric_candidate_reprojection_observations.json").read_text(encoding="utf-8")
    )
    first_view_quality = photometric_observations["views"][0]["quality"]
    assert first_view_quality["photometric_refinement_enabled"] is True
    assert first_view_quality["photometric_refined_point_count"] == 24
    assert first_view_quality["photometric_used_point_count"] > 0
