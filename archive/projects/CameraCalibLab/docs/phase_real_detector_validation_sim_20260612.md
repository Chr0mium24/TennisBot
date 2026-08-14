# Phase Real Detector Validation Simulations

Date: 2026-06-12

## Scope

This document records simulations run before changing the real phase detector.
The goal is to avoid assuming that a detector redesign will fix the hardware
RMS. The simulations check three claims:

1. The existing P0/P1 photometric route can achieve sub-0.1 px accuracy in its
   synthetic route contract.
2. A per-point residual gate can protect `calibrateCamera` from sparse bad
   phase points.
3. These simulations do not yet prove that the current real USB capture will
   reach 0.1 px without implementing and testing the real-image detector path.

## Commands

```bash
uv run camera-calib-lab experiment run \
  --config experiments/definitions/phase_photometric_precision.yaml \
  --output runs/experiments/phase_real_detector_validation/phase_photometric_precision.json

uv run camera-calib-lab experiment run \
  --config experiments/definitions/phase_route_scorecard.yaml \
  --output runs/experiments/phase_real_detector_validation/phase_route_scorecard.json

uv run camera-calib-lab experiment run \
  --config experiments/definitions/phase_route_p1_scorecard.yaml \
  --output runs/experiments/phase_real_detector_validation/phase_route_p1_scorecard.json
```

The per-point gate simulation output was written to:

```text
runs/experiments/phase_real_detector_validation/per_point_gate_simulation.json
```

## Photometric Precision Baseline

Experiment:
`runs/experiments/phase_real_detector_validation/phase_photometric_precision.json`

Dataset:

- Source: `synthetic_phase_photometric`
- Samples: 8
- Patch size: 72 px
- Pitch: 18 px
- Phase steps: 4
- Observed imaging: elliptic defocus, gamma 2.2, exposure 0.9

Results:

| method | ROI RMS px | ROI P95 px | max px | photometric residual RMS |
|---|---:|---:|---:|---:|
| `phase.mono.reprojection.strict` | 0.031433 | 0.034269 | 0.034721 | n/a |
| `phase.mono.photometric_candidate_reprojection` | 0.000815 | 0.001228 | 0.001258 | 0.001838 |

Evidence-supported reading:

- The local ROI photometric candidate model is substantially more accurate than
  direct phase center estimation in this synthetic local-patch contract.
- This is not yet a full real-image detector test.

## P0 Route Scorecard

Experiment:
`runs/experiments/phase_real_detector_validation/phase_route_scorecard.json`

Dataset:

- Source: `synthetic_phase_route_scorecard`
- Image size: 960 x 540
- Grid: 6 x 4
- Views: 6
- Validation views: 1
- Patch size: 72 px
- Pitch: 18 px
- Scenarios: `elliptic_defocus`, `mismatched_defocus`

Summary result:

- Status: ready
- Recommended method: `phase.mono.photometric_candidate_reprojection`
- Route readiness score: 1.0
- Multiview validation RMS: 0.001066 px
- Sweep validation RMS: 0.000942 px
- Fullboard grid validation image RMS: 0.110472 px

Stage comparison:

| stage | method | validation RMS px | ROI RMS px |
|---|---|---:|---:|
| multiview | strict | 0.023370 | 0.026053 |
| multiview | photometric candidate | 0.001048 | 0.001124 |
| validation sweep | strict | 0.034147 | 0.037242 |
| validation sweep | photometric candidate | 0.000942 | 0.000999 |

Evidence-supported reading:

- In the P0 synthetic route contract, photometric candidate refinement is the
  only route that reaches approximately 0.001 px validation RMS.
- Fullboard validation remains around 0.11 px, so the route has two different
  precision scales: sparse/multiview route RMS and fullboard grid consistency.

## P1 Scorecard

Experiment:
`runs/experiments/phase_real_detector_validation/phase_route_p1_scorecard.json`

Dataset:

- Source: `synthetic_phase_route_p1_scorecard`
- Image size: 640 x 360
- Grid: 4 x 3
- Views: 4
- Validation views: 1
- Patch size: 48 px
- Pitch: 14 px
- Degradation scenarios:
  - `motion_plus_defocus`
  - `low_exposure`
  - `screen_refraction_proxy`

Summary result:

- Status: ready
- P1 readiness score: 1.0
- Best phase validation RMS: 0.001618 px
- Corner refinement RMS: 0.000980 px
- Passive max validation RMS: 0.205694 px

Degradation results:

| scenario | strict held-out RMS px | photometric held-out RMS px | improvement ratio |
|---|---:|---:|---:|
| motion plus defocus | 0.060351 | 0.001078 | 0.017865 |
| low exposure | 0.032335 | 0.000985 | 0.030460 |
| screen refraction proxy | 0.047872 | 0.000881 | 0.018411 |

Evidence-supported reading:

- In the P1 synthetic degradation contract, photometric candidate refinement
  stays near 0.001 px and improves strongly over strict phase center estimation.
- The P1 scorecard explicitly states that physical hardware evidence is still a
  separate run input.

## Per-Point Gate Simulation

Output:
`runs/experiments/phase_real_detector_validation/per_point_gate_simulation.json`

Synthetic setup:

- Image size: 960 x 540
- Views: 6
- Points per view: 24
- Clean point noise: 0.03 px
- Injected outliers: 4 points per view
- Outlier sigma: 22 px
- Gate: per-view RANSAC homography from planar object points to image points,
  then residual threshold at 2 px or 5 px.

Calibration results:

| case | accepted views | point count | calibration RMS px | max per-view RMS px |
|---|---:|---:|---:|---:|
| clean, no gate | 6 | 144 | 0.040528 | 0.046543 |
| outliers, no gate | 6 | 144 | 12.638891 | 16.567352 |
| outliers, 2 px gate | 6 | 120 | 0.037845 | 0.046073 |
| outliers, 5 px gate | 6 | 120 | 0.037845 | 0.046073 |

Gate behavior:

- Each view kept 20 / 24 points.
- Each view rejected the 4 injected outlier points.
- Before gate, per-view homography residual RMS was about 10.55 to 18.22 px.
- After gate, per-view homography residual RMS was about 0.069 to 0.153 px.

Evidence-supported reading:

- A per-point residual gate is effective in this sparse-outlier simulation.
- This supports adding per-point filtering before `calibrateCamera`.
- This simulation does not validate dense correlated phase bias, where many
  points move coherently and homography gating may not reject them.

## What Is Proven

These runs prove:

- The existing synthetic P0/P1 photometric route reaches roughly 0.001 px under
  its modeled conditions.
- Per-point homography residual gating can prevent sparse bad points from
  dominating the calibration solve.

These runs do not prove:

- The current real USB capture will reach 0.1 px after detector changes.
- The current full-frame real detector already behaves like the P0/P1
  photometric route.
- Homography residual gating alone can fix the observed hardware session, where
  all views have large systematic phase error.

## Implementation Implication

The next implementation should be framed as a tested hypothesis:

- Add per-point residual gating first because the sparse-outlier simulation
  directly validates it.
- Add real-image ROI/photometric refinement behind diagnostics and gates, then
  rerun the real hardware session to measure whether it reduces the observed
  47-51 source-px phase error.
- Do not claim the hardware path is solved until a real capture artifact shows
  the expected RMS improvement.
