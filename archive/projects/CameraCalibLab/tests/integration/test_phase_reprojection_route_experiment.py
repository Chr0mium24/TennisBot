from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_phase_reprojection_route_experiment_writes_route_artifacts(tmp_path: Path) -> None:
    config_path = tmp_path / "phase_route_smoke.yaml"
    output_dir = tmp_path / "phase_route_smoke"
    config_path.write_text(
        """
id: phase_route_smoke
title: Phase Route Smoke
dataset:
  source: synthetic_phase_reprojection_route
  topology: mono
  seed: 7
  image_size: [640, 360]
  cols: 4
  rows: 3
  view_count: 4
  validation_views: 1
  patch_size_px: 48
  pitch_px: 14.0
  center_jitter_px: 5.0
methods:
  - phase.mono.reprojection.strict
  - phase.mono.photometric_candidate_reprojection
metrics:
  primary: held_out_validation_rms_px
  secondary:
    - calibration_rms_px
    - roi_center_rms_px
outputs:
  run_dir: runs/experiments/phase_route_smoke
""",
        encoding="utf-8",
    )

    exit_code = main(["experiment", "run", "--config", str(config_path), "--output", str(output_dir)])

    assert exit_code == 0
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    rows = {row["method"]: row for row in result["metrics"]["method_rows"]}
    strict = rows["phase.mono.reprojection.strict"]["metrics"]
    photometric = rows["phase.mono.photometric_candidate_reprojection"]["metrics"]

    assert result["status"] == "ready"
    assert result["recommendation"] == "phase.mono.photometric_candidate_reprojection"
    assert photometric["held_out_validation_rms_px"] < strict["held_out_validation_rms_px"]
    assert photometric["roi_center_rms_px"] < strict["roi_center_rms_px"]
    assert (output_dir / "artifacts" / "phase_mono_photometric_candidate_reprojection_phase_observation.json").is_file()
    route_result = json.loads(
        (output_dir / "artifacts" / "phase_mono_photometric_candidate_reprojection_phase_route_result.json").read_text(
            encoding="utf-8"
        )
    )
    assert route_result["accepted"] is True
    assert route_result["schema_version"] == 1


def test_phase_reprojection_sweep_experiment_writes_acceptance_artifact(tmp_path: Path) -> None:
    config_path = tmp_path / "phase_route_sweep_smoke.yaml"
    output_dir = tmp_path / "phase_route_sweep_smoke"
    config_path.write_text(
        """
id: phase_route_sweep_smoke
title: Phase Route Sweep Smoke
dataset:
  source: synthetic_phase_reprojection_sweep
  topology: mono
  seed: 7
  repeats: 1
  scenarios: [elliptic_defocus]
  image_size: [640, 360]
  cols: 4
  rows: 3
  view_count: 4
  validation_views: 1
  patch_size_px: 48
  pitch_px: 14.0
  center_jitter_px: 5.0
methods:
  - phase.mono.reprojection.strict
  - phase.mono.photometric_candidate_reprojection
metrics:
  primary: validation_rms_px
  secondary:
    - calibration_rms_px
    - roi_center_rms_px
outputs:
  run_dir: runs/experiments/phase_route_sweep_smoke
""",
        encoding="utf-8",
    )

    exit_code = main(["experiment", "run", "--config", str(config_path), "--output", str(output_dir)])

    assert exit_code == 0
    sweep = json.loads((output_dir / "artifacts" / "phase_reprojection_validation_sweep.json").read_text(encoding="utf-8"))
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))

    assert result["status"] == "ready"
    assert sweep["accepted"] is True
    assert sweep["acceptance"]["validation_rms_ratio"] < 0.1
    assert sweep["summary"]["phase.mono.photometric_candidate_reprojection"]["validation_rms_px"] < 0.003
