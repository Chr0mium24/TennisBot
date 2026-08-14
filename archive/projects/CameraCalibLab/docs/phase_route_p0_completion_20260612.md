# Phase Route P0 Completion

Date: 2026-06-12

## Summary

The synthetic P0 phase reprojection route is now complete as a route-level artifact chain.

Completed P0 items:

- `routes/phase_reprojection/` route layer.
- `PhaseObservation` and `PhaseRouteResult` artifacts.
- Multiview phase-grid reprojection route.
- Phase reprojection validation sweep.
- Full-board photometric route stage.
- Route scorecard.
- Route readiness report.
- Route handoff JSON and Markdown.

## Final P0 Experiment

Command:

```bash
uv run camera-calib-lab experiment run \
  --config experiments/definitions/phase_route_scorecard.yaml \
  --output runs/experiments/phase_route_scorecard
```

Result: `ready`

Recommendation: `phase.mono.photometric_candidate_reprojection`

## P0 Gate Results

| Gate | Value | Threshold | Accepted |
| --- | ---: | ---: | --- |
| multiview validation RMS | `0.001065951382772588` | `0.002` | `true` |
| sweep validation RMS | `0.0009421838913143467` | `0.002` | `true` |
| sweep validation improvement ratio | `0.027591766503013232` | `0.95` | `true` |
| full-board grid consistency RMS | `0.11047150374198336` | `0.5` | `true` |
| route readiness score | `1.0` | `1.0` | `true` |

## Required P0 Artifacts

The scorecard experiment writes:

- `artifacts/phase_route_multiview_results.json`
- `artifacts/phase_reprojection_validation_sweep.json`
- `artifacts/phase_route_fullboard_results.json`
- `artifacts/phase_route_scorecard.json`
- `artifacts/phase_route_readiness.json`
- `artifacts/phase_route_handoff.json`
- `artifacts/phase_route_handoff.md`

## Remaining Work Outside P0

The following are still important, but they are no longer P0 blockers for the synthetic phase route:

- Real captured phase mono/stereo route using the same route artifacts.
- Degradation gates for motion blur, exposure, screen refraction, and other stress cases.
- RMS summary aggregation across route families.
- Deeper full-board PSF/ISP nuisance selection and full camera-intrinsic bundle adjustment.
- Phase capture corner proposal/refinement report for real captures.
- Passive target advanced rehearsals.
