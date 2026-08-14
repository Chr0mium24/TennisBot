# View Count vs RMS Simulation

Date: 2026-06-12

## Question

Does capturing more different views really reduce calibration RMS?

This simulation separates three metrics:

- Training reprojection RMS: the RMS reported by `calibrateCamera` on the same
  views used for solving.
- Held-out reprojection RMS: reprojection RMS on separate validation poses after
  estimating the pose with the solved intrinsics.
- Intrinsic error: absolute error against the known synthetic camera matrix.

The distinction matters because training RMS alone can stay near the image-point
noise floor even when the estimated intrinsics are poor.

## Commands

The built-in pose coverage sweep was run first:

```bash
uv run camera-calib-lab simulate pose-coverage \
  --config experiments/definitions/pose_coverage_sweep.yaml \
  --output runs/experiments/view_count_rms_validation/pose_coverage_sweep.json
```

The built-in sweep currently produces an 8-view synthetic result and does not
fully sweep the `factors.view_count` values, so a direct repeated simulation was
also run and saved to:

```text
runs/experiments/view_count_rms_validation/view_count_vs_rms_simulation.json
```

## Direct Simulation Setup

- Image size: 1280 x 720
- Target grid: 8 x 6
- Points per view: 48
- Image-point noise: 0.08 px Gaussian
- Repeats per view count: 40
- View counts: 3, 4, 6, 8, 12, 16
- Pose sets:
  - `diverse`: larger tilt, translation, and distance variation
  - `narrow`: small fronto-parallel-ish pose variation

## Diverse Pose Results

Mean values over 40 repeats:

| views | train RMS px | held-out RMS px | fx abs err px | fy abs err px | cx abs err px | cy abs err px |
|---:|---:|---:|---:|---:|---:|---:|
| 3 | 0.1075 | 0.2003 | 3.35 | 3.30 | 1.31 | 1.31 |
| 4 | 0.1081 | 0.1561 | 2.49 | 2.45 | 1.38 | 1.23 |
| 6 | 0.1095 | 0.1298 | 1.31 | 1.31 | 0.75 | 0.78 |
| 8 | 0.1088 | 0.1206 | 1.06 | 1.06 | 0.76 | 0.49 |
| 12 | 0.1093 | 0.1150 | 0.94 | 0.94 | 0.55 | 0.54 |
| 16 | 0.1092 | 0.1110 | 0.84 | 0.83 | 0.50 | 0.44 |

Interpretation:

- Training RMS does not meaningfully decrease with more views. It stays around
  0.108-0.109 px because the image-point noise is 0.08 px per axis.
- Held-out RMS improves from 0.2003 px at 3 views to 0.1110 px at 16 views.
- Intrinsic errors also decrease: fx error drops from 3.35 px to 0.84 px.

## Narrow Pose Results

Mean values over 40 repeats:

| views | train RMS px | held-out RMS px | fx abs err px | fy abs err px | cx abs err px | cy abs err px |
|---:|---:|---:|---:|---:|---:|---:|
| 3 | 0.1089 | 0.1150 | 86.51 | 86.05 | 3.39 | 3.66 |
| 4 | 0.1084 | 0.1116 | 49.51 | 49.24 | 2.44 | 2.40 |
| 6 | 0.1086 | 0.1103 | 32.71 | 32.55 | 1.78 | 1.34 |
| 8 | 0.1085 | 0.1103 | 27.51 | 27.37 | 1.26 | 1.12 |
| 12 | 0.1085 | 0.1093 | 17.90 | 17.80 | 0.68 | 0.93 |
| 16 | 0.1095 | 0.1097 | 13.98 | 13.91 | 0.89 | 0.88 |

Interpretation:

- Training RMS still does not reveal the problem.
- Held-out RMS on similarly narrow poses also looks good, around 0.11 px.
- But intrinsic error remains very large, even at 16 views. This is the planar
  calibration degeneracy: many similar views can fit their own poses while still
  estimating poor intrinsics.

## Answer

More views can reduce validation RMS and intrinsic error, but only when the
added views increase pose diversity.

In this simulation:

- Diverse 3 to 16 views reduced held-out RMS from 0.2003 px to 0.1110 px.
- Diverse 3 to 16 views reduced fx/fy error from about 3.3 px to about 0.84 px.
- Narrow 3 to 16 views reduced fx/fy error from about 86 px to about 14 px, but
  still left the calibration intrinsically poor.
- Training RMS alone stayed almost unchanged in both cases.

## Practical Rule For Current Hardware Capture

Do not judge capture quality only by final training RMS.

For real phase capture, more views should help only if they add:

- tilt variation around both x and y axes,
- different target positions across the image,
- distance variation,
- edge/corner coverage,
- no extra bad phase frames.

If additional views are near-duplicates, blurred, overexposed, or have systematic
phase bias, they may not lower RMS and can make the solve worse unless per-point
and per-view gates reject them.
