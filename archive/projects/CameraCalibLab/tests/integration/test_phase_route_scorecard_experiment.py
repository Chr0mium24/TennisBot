from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_phase_route_scorecard_experiment_writes_handoff_artifacts(tmp_path: Path) -> None:
    config_path = tmp_path / "phase_scorecard_smoke.yaml"
    output_dir = tmp_path / "phase_scorecard_smoke"
    config_path.write_text(
        """
id: phase_scorecard_smoke
title: Phase Scorecard Smoke
dataset:
  source: synthetic_phase_route_scorecard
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
  board_size_px: [180, 120]
  margin_px: 18
  coarse_corner_noise_px: 3
  residual_stride: 3
  optimization_steps_px: [2.0, 0.8, 0.25, 0.1]
  max_multiview_validation_rms_px: 0.003
  max_sweep_validation_rms_px: 0.003
  max_fullboard_grid_rms_px: 0.8
methods:
  - phase.mono.reprojection.strict
  - phase.mono.photometric_candidate_reprojection
metrics:
  primary: route_readiness_score
  secondary:
    - multiview_validation_rms_px
    - sweep_validation_rms_px
    - fullboard_grid_validation_image_rms_px
outputs:
  run_dir: runs/experiments/phase_scorecard_smoke
""",
        encoding="utf-8",
    )

    exit_code = main(["experiment", "run", "--config", str(config_path), "--output", str(output_dir)])

    assert exit_code == 0
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    scorecard = json.loads((output_dir / "artifacts" / "phase_route_scorecard.json").read_text(encoding="utf-8"))
    readiness = json.loads((output_dir / "artifacts" / "phase_route_readiness.json").read_text(encoding="utf-8"))
    handoff = json.loads((output_dir / "artifacts" / "phase_route_handoff.json").read_text(encoding="utf-8"))

    assert result["status"] == "ready"
    assert result["recommendation"] == "phase.mono.photometric_candidate_reprojection"
    assert scorecard["accepted"] is True
    assert scorecard["metrics"]["route_readiness_score"] == 1.0
    assert readiness["blockers"] == []
    assert handoff["accepted"] is True
    assert (output_dir / "artifacts" / "phase_route_handoff.md").is_file()
