from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_phase_decode_experiment_writes_standard_artifacts(tmp_path: Path) -> None:
    output_dir = tmp_path / "phase_decode_smoke"

    exit_code = main(
        [
            "experiment",
            "run",
            "--config",
            "experiments/definitions/phase_decode_smoke.yaml",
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
    assert rows[0]["metrics"]["detection_success_rate"] == 1.0
    assert rows[0]["metrics"]["decode_center_rms_px"] <= 1.0
    phase_manifest = json.loads(
        (output_dir / "artifacts" / "phase_mono_reprojection_strict_phase_manifest.json").read_text(encoding="utf-8")
    )
    assert phase_manifest["render_model"] == "homography_warped_phase_capture"
    assert "source_to_image_homography" in phase_manifest["geometry"]
    assert (output_dir / "config.yaml").exists()
    assert (output_dir / "manifest.json").exists()
    assert (output_dir / "summary.md").exists()
    assert (output_dir / "artifacts" / "phase_assets" / "phase_mono_reprojection_strict" / "frames" / "phase_00.png").exists()
    assert (output_dir / "artifacts" / "phase_mono_reprojection_strict_observations.json").exists()


def test_phase_gate_compare_runs_strict_and_relaxed_methods(tmp_path: Path) -> None:
    output_dir = tmp_path / "phase_gate_compare"

    exit_code = main(
        [
            "compare",
            "mono",
            "--config",
            "experiments/definitions/phase_gate_compare.yaml",
            "--output",
            str(output_dir),
        ]
    )

    assert exit_code == 0
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    methods = {row["method"] for row in result["metrics"]["method_rows"]}
    assert methods == {"phase.mono.reprojection.strict", "phase.mono.reprojection.relaxed"}
    assert result["rankings"]
    assert (output_dir / "artifacts" / "phase_mono_reprojection_strict_observations.json").exists()
    assert (output_dir / "artifacts" / "phase_mono_reprojection_relaxed_observations.json").exists()
