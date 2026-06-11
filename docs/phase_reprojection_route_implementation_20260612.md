# Phase Reprojection Route Implementation

Date: 2026-06-12

## Purpose

This document records the first implementation pass for the new `routes/phase_reprojection/` architecture.
The goal is to stop putting high-order phase calibration logic directly into generic experiment runner code.

## What Was Added

### Route Module

New package:

```text
src/camera_calib_lab/routes/
  phase_reprojection/
    __init__.py
    route.py
```

The route module owns the synthetic phase reprojection route:

```text
synthetic multiview phase grid
  -> per-control-point phase observation
  -> phase ROI direct decode or photometric candidate refinement
  -> generic ObservationSet
  -> mono calibration
  -> held-out validation
  -> route gates
  -> PhaseRouteResult
```

### Phase Artifacts

New contract module:

```text
src/camera_calib_lab/contracts/phase_route.py
```

New first-class artifact types:

- `PhaseControlPointObservation`
- `PhaseObservationView`
- `PhaseObservation`
- `PhaseRouteResult`

These record phase-specific data that does not fit cleanly into the generic passive-target `ObservationSet`, including:

- truth/coarse/estimated image points;
- ROI truth/initial/estimated centers;
- ROI error;
- selected photometric candidate;
- photometric residual;
- route gates and validation metrics.

### Experiment Sources

New experiment dataset sources:

- `synthetic_phase_reprojection_route`
- `synthetic_phase_reprojection_sweep`

New experiment definitions:

```text
experiments/definitions/phase_grid_reprojection_route.yaml
experiments/definitions/phase_reprojection_validation_sweep.yaml
experiments/definitions/phase_fullboard_photometric_route.yaml
experiments/definitions/phase_route_scorecard.yaml
```

## Experiment Results

Commands run:

```bash
uv run camera-calib-lab experiment run \
  --config experiments/definitions/phase_grid_reprojection_route.yaml \
  --output runs/experiments/phase_grid_reprojection_route

uv run camera-calib-lab experiment run \
  --config experiments/definitions/phase_reprojection_validation_sweep.yaml \
  --output runs/experiments/phase_reprojection_validation_sweep

uv run camera-calib-lab experiment run \
  --config experiments/definitions/phase_fullboard_photometric_route.yaml \
  --output runs/experiments/phase_fullboard_photometric_route

uv run camera-calib-lab experiment run \
  --config experiments/definitions/phase_route_scorecard.yaml \
  --output runs/experiments/phase_route_scorecard
```

### Multiview Route

Result: `ready`

| Method | Held-out validation RMS px | Calibration RMS px | ROI center RMS px |
| --- | ---: | ---: | ---: |
| `phase.mono.reprojection.strict` | `0.025484626822316416` | `0.023370445061182396` | `0.026053006623318796` |
| `phase.mono.photometric_candidate_reprojection` | `0.001065951382772588` | `0.0010483978570809914` | `0.001123663720826925` |

Recommendation: `phase.mono.photometric_candidate_reprojection`

### Validation Sweep

Result: `ready`

Sweep settings:

- scenarios: `elliptic_defocus`, `mismatched_defocus`
- repeats: `2`
- methods: strict phase reprojection and photometric candidate phase reprojection

| Method | Runs | Validation RMS px | Calibration RMS px | ROI center RMS px |
| --- | ---: | ---: | ---: | ---: |
| `phase.mono.reprojection.strict` | `4` | `0.0341472841621595` | `0.03393910251328229` | `0.037242428732506876` |
| `phase.mono.photometric_candidate_reprojection` | `4` | `0.0009421838913143467` | `0.0009246213863864379` | `0.0009992533896198844` |

Acceptance:

- validation RMS ratio: `0.027591766503013232`
- calibration RMS ratio: `0.027243542637127225`
- accepted: `true`

### Full-Board Photometric Route

Result: `ready`

This stage optimizes a full-board homography using an intensity residual over a rendered phase texture.
It is the first rebuilt full-board photometric route artifact, but it is not yet full camera-intrinsic bundle adjustment.

| Method | Grid validation image RMS px | Fullboard center RMS px | Fullboard corner RMS px | Fullboard residual RMS |
| --- | ---: | ---: | ---: | ---: |
| `phase.mono.reprojection.strict` | `3.880639044501215` | `3.880639044501215` | `4.873602111037477` | `0.08846173605015431` |
| `phase.mono.photometric_candidate_reprojection` | `0.40406716676094917` | `0.40406716676094917` | `1.0639632498826022` | `0.019504063642524362` |

Recommendation: `phase.mono.photometric_candidate_reprojection`

Gates:

- fullboard residual improved: `true`
- fullboard geometry improved: `true`
- grid consistency: `true`

### Route Scorecard, Readiness, And Handoff

Result: `ready`

The scorecard aggregates the P0 multiview, validation sweep, and full-board photometric stage outputs into one route-level decision artifact.

| Gate | Value | Threshold | Accepted |
| --- | ---: | ---: | --- |
| multiview validation RMS | `0.001065951382772588` | `0.002` | `true` |
| sweep validation RMS | `0.0009421838913143467` | `0.002` | `true` |
| sweep validation improvement ratio | `0.027591766503013232` | `0.95` | `true` |
| full-board grid consistency RMS | `0.11047150374198336` | `0.5` | `true` |
| route readiness score | `1.0` | `1.0` | `true` |

Artifacts:

- `phase_route_multiview_results.json`
- `phase_reprojection_validation_sweep.json`
- `phase_route_fullboard_results.json`
- `phase_route_scorecard.json`
- `phase_route_readiness.json`
- `phase_route_handoff.json`
- `phase_route_handoff.md`

## Remaining P0 Work

This implementation adds the route layer and connects the multiview route, validation sweep, first full-board photometric stage, and route scorecard/readiness/handoff.
The synthetic P0 phase route is now complete as a route-level artifact chain.

Still outside P0:

- full legacy-equivalent degradation gates;
- real captured phase mono/stereo route using the same `PhaseObservation` and `PhaseRouteResult` contracts.
- deeper full-board PSF/ISP nuisance selection and full camera-intrinsic bundle adjustment.

## Performance Note

The route is intentionally correct before being fast.
The photometric candidate search currently runs per control point and can make full sweeps slow.
Future optimization should add caching, vectorization, or sample-size controls without changing the artifact contract.
