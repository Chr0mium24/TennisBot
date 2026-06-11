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
    rows = result["metrics"]["method_rows"]
    assert len(rows) == 1
    assert rows[0]["method"] == "phase.mono.reprojection.strict"
    metrics = rows[0]["metrics"]
    assert metrics["detection_success_rate"] == 1.0
    assert metrics["accepted_views"] == 6
    assert metrics["validation_rms_px"] <= 1.0
    assert metrics["decode_center_rms_px"] <= 1.0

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
