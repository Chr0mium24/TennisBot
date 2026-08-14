# Calibration Experiment Architecture

Date: 2026-06-11

## Goal

The experiment architecture should answer calibration questions with repeatable evidence:

- which method works better under a known condition;
- which target pattern is most robust;
- how much pose coverage is enough;
- whether real captured data matches simulation prediction;
- whether a code change regressed calibration quality.

This is about experiment design, not only unit tests.

## Core Rule

Every experiment must be config-driven, reproducible, and report-backed.

An experiment run must write:

```text
runs/experiments/<run_id>/
  config.yaml
  manifest.json
  result.json
  summary.md
  artifacts/
    overlays/
    plots/
    failed_cases/
    tables/
```

`config.yaml` records intent. `manifest.json` records resolved inputs and versions. `result.json` records machine-readable metrics. `summary.md` records human-readable conclusions.

## Project Layout

The standalone project should include:

```text
experiments/
  definitions/
    mono_method_compare.yaml
    stereo_method_compare.yaml
    phase_pattern_sweep.yaml
    pose_coverage_sweep.yaml
    imaging_mismatch_sweep.yaml
  presets/
    local_4k_usb_camera.yaml
    synthetic_fast.yaml
    synthetic_strict.yaml

src/camera_calib_lab/
  experiments/
    __init__.py
    registry.py
    config.py
    runner.py
    sweep.py
    result_schema.py
    report.py
```

The definitions are user-editable. The Python modules validate, run, and report them.

## Experiment Config Contract

Each experiment definition should include:

```yaml
id: phase_pattern_sweep
title: Phase Pattern Robustness Sweep
hypothesis: Multi-frequency phase patterns reduce decode failures under blur.
dataset:
  source: synthetic
  topology: mono
  seed: 20260611
methods:
  - phase_single_frequency
  - phase_multi_frequency
factors:
  blur_sigma_px: [0.0, 0.8, 1.6, 2.4]
  exposure_scale: [0.7, 1.0, 1.3]
metrics:
  primary: decode_center_rms_px
  secondary:
    - decode_p95_px
    - detection_failure_rate
    - calibration_rms_px
outputs:
  run_dir: runs/experiments/phase_pattern_sweep
```

All fields should be validated before a run starts.

## Experiment Types

| Type | Input | Ground Truth | Primary Output |
|---|---|---:|---|
| Synthetic unit experiment | generated target observations | Yes | algorithm correctness |
| Synthetic image experiment | rendered images | Yes | detection and calibration error |
| Real capture audit | captured images | No | data readiness |
| Real method comparison | captured images | No | method ranking and diagnostics |
| Mixed prediction check | synthetic + real summary | Partial | prediction error and model mismatch |

## Run Pipeline

Each experiment should follow the same pipeline:

1. Resolve config and seed.
2. Build or load dataset.
3. Run target detection.
4. Run calibration or simulation task.
5. Compute metrics.
6. Rank methods when multiple methods exist.
7. Save artifacts and failed cases.
8. Write `result.json`.
9. Write `summary.md`.

Real and simulated data should share steps 3 through 9.

## Metrics

Use a small set of stable metrics before adding many specialized ones:

| Metric | Applies To | Meaning |
|---|---|---|
| `detection_success_rate` | all methods | fraction of usable views |
| `corner_rms_px` | passive targets | detected point error when ground truth exists |
| `decode_center_rms_px` | phase | decoded center/correspondence error |
| `decode_p95_px` | phase | tail error for phase decode |
| `roi_center_rms_px` | phase photometric | local ROI center error after PSF/ISP-aware refinement |
| `photometric_residual_rms` | phase photometric | image residual after affine brightness matching |
| `calibration_rms_px` | mono/stereo | OpenCV reprojection RMS |
| `validation_rms_px` | mono/stereo | held-out reprojection RMS |
| `epipolar_rms_px` | stereo | stereo consistency |
| `rectification_y_p95_px` | stereo | rectification residual |
| `pose_coverage_score` | all calibration | pose diversity and conditioning |
| `failure_rate` | all experiments | invalid or rejected cases |

## Acceptance Gates

Early gates should be strict enough to catch regressions but not pretend the method is finished.

| Gate | Required Before |
|---|---|
| Synthetic detector RMS is stable on fixed seed fixtures | merging detector changes |
| Synthetic mono/stereo calibration returns known intrinsics within tolerance | trusting solver ports |
| Phase strict gate reports failures clearly | real phase capture runs |
| Real capture audit writes actionable failed-view diagnostics | using real datasets for comparison |
| Comparison reports include ranking and caveats | deleting board-web calibration |

## Test Relationship

Unit tests should protect math and schema. Integration tests should protect CLI and file contracts. Experiments should protect scientific claims.

```text
tests/unit/
  fast, deterministic, no large images

tests/integration/
  CLI and small fixtures

experiments/
  repeatable studies and longer sweeps
```

Experiments can be slower than tests, but each important experiment should have a small smoke preset that runs quickly in CI or before a migration commit.

## Result Schema

`result.json` should have a stable top-level shape:

```json
{
  "experiment_id": "phase_pattern_sweep",
  "run_id": "20260611_153000_phase_pattern_sweep",
  "status": "passed",
  "dataset": {},
  "methods": [],
  "metrics": {},
  "rankings": [],
  "failures": [],
  "artifacts": [],
  "recommendation": "phase_multi_frequency",
  "caveats": []
}
```

The exact nested schemas can evolve, but these top-level keys should remain stable.

## Reporting Standard

`summary.md` should include:

- hypothesis;
- dataset and hardware/simulation parameters;
- methods compared;
- primary metric table;
- failed cases;
- recommendation;
- caveats;
- next experiment.

This makes every experiment useful six months later, not just on the day it was run.
