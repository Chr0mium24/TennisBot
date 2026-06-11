# Calibration Method Comparison Protocol

Date: 2026-06-11

## Goal

The method comparison protocol decides which calibration method is best for a given hardware setup and dataset.

It should compare methods with the same data policy, metric definitions, train/validation split, and reporting format.

## Methods In Scope

| Method | Target Type | Mono | Stereo | Notes |
|---|---|---:|---:|---|
| Checkerboard | passive | Yes | Yes | Baseline, simple, well understood |
| ChArUco | passive | Yes | Yes | Strong default for partial views |
| Circle grid | passive | Yes | Optional | Useful robustness comparison |
| Active phase screen target | active display | Yes | Yes | Advanced method, screen/display not projector |

## Dataset Requirements

Each comparison dataset should define:

- topology: mono or stereo;
- camera device and resolution;
- target physical dimensions;
- capture date;
- method-specific target settings;
- accepted and rejected views;
- train/validation split.

Real datasets should keep raw frames immutable. Derived detections and reports go under `runs/`.

## Train/Validation Split

Do not rank methods only on the same views used for solving.

Recommended default:

- use 70 percent of valid views for calibration;
- use 30 percent for validation;
- keep the split deterministic by seed;
- report both calibration RMS and validation RMS;
- for small datasets, use leave-one-view-out validation.

## Fairness Rules

1. Use the same camera model unless a method explicitly requires more parameters.
2. Use the same accepted view set when methods can detect the same view.
3. Report detection failures separately from calibration RMS.
4. Do not hide failed views by silently dropping them.
5. Use the same validation split across methods.
6. Keep phase strict and relaxed gates as separate method variants.
7. Do not compare projector-camera calibration against the MVP screen target workflow.

## Metric Table

| Metric | Mono | Stereo | Synthetic | Real | Ranking Direction |
|---|---:|---:|---:|---:|---|
| `detection_success_rate` | Yes | Yes | Yes | Yes | higher |
| `calibration_rms_px` | Yes | Yes | Yes | Yes | lower |
| `validation_rms_px` | Yes | Yes | Yes | Yes | lower |
| `intrinsics_error_pct` | Yes | Yes | Yes | No | lower |
| `distortion_error` | Yes | Yes | Yes | No | lower |
| `epipolar_rms_px` | No | Yes | Yes | Yes | lower |
| `rectification_y_p95_px` | No | Yes | Yes | Yes | lower |
| `decode_center_rms_px` | phase | phase | Yes | optional | lower |
| `decode_p95_px` | phase | phase | Yes | optional | lower |
| `pose_coverage_score` | Yes | Yes | Yes | Yes | higher |
| `manual_capture_burden` | Yes | Yes | No | Yes | lower |

## Comparison Commands

Recommended CLI:

```bash
uv run camera-calib-lab compare mono \
  --session captures/local/session001 \
  --methods checkerboard.mono.opencv,charuco.mono.opencv,phase.mono.reprojection.strict \
  --output runs/experiments/local_mono_method_compare

uv run camera-calib-lab compare stereo \
  --config experiments/definitions/synthetic_stereo_smoke.yaml \
  --output runs/experiments/local_stereo_method_compare

uv run camera-calib-lab compare mono \
  --config experiments/definitions/phase_gate_compare.yaml \
  --output runs/experiments/phase_gate_compare
```

## Result Contract

Each comparison writes:

```text
runs/experiments/<comparison_id>/
  config.yaml
  manifest.json
  result.json
  summary.md
  artifacts/
    ranking.csv
    residuals.csv
    failed_views.csv
    overlays/
    plots/
```

`summary.md` should include:

- short answer;
- dataset summary;
- methods compared;
- primary ranking table;
- failure table;
- best method for current data;
- caveats;
- recommended next capture.

## Ranking Policy

Use a transparent score, not a hidden decision.

Suggested default:

```text
score =
  0.35 * normalized_validation_rms
+ 0.20 * normalized_detection_failure_rate
+ 0.15 * normalized_epipolar_or_reprojection_tail
+ 0.15 * normalized_pose_coverage_penalty
+ 0.15 * normalized_capture_burden
```

Lower score is better.

For mono experiments, replace epipolar residual with reprojection p95. For synthetic experiments, include intrinsics error as an additional reported metric, but keep validation RMS visible because it also exists for real data.

## Required Comparisons Before Migration Completion

The standalone project should pass these before board-web calibration is deleted:

| Comparison | Dataset | Required Output |
|---|---|---|
| Synthetic mono checkerboard vs ChArUco | generated small fixture | ranking and known-intrinsics error |
| Synthetic mono ChArUco vs phase | generated small fixture | ranking and phase decode metrics |
| Synthetic stereo ChArUco vs phase | generated small fixture | stereo extrinsics and rectification metrics |
| Local real phase strict vs relaxed | local USB camera/display phase session | strict/relaxed ranking, failure reasons, review HTML, prediction report, and actionable next capture |
| Local real mono method comparison | local USB camera passive session | best method recommendation, review HTML, prediction report, and final hardware validation JSON/Markdown |

The local real-data rows are considered complete only when `hardware finalize --phase --phase-comparison` writes accepted validation, status-bound evidence, status reports, and an accepted completion-audit gate report for the saved passive and phase artifacts. `hardware audit --completion-audit ...` may be rerun to regenerate the same final gate. `hardware complete` must then accept the final bundle before the migration completion row is treated as proven.

## Interpreting Results

A method is not better just because one RMS is lower.

Prefer the method that has:

- low validation error;
- stable intrinsics across folds;
- high detection success;
- good pose coverage;
- understandable failure cases;
- reasonable capture burden.

For the current local setup, ChArUco is likely the practical passive baseline, and phase is the advanced method to validate through simulation and strict real-data diagnostics.
