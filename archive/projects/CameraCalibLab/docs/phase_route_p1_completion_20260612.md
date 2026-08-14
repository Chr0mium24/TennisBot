# Phase Route P1 Completion

Date: 2026-06-12

## Summary

The P1 phase-route issues are now covered by a route-level scorecard artifact chain.

Implemented P1 areas:

- Advanced PSF/ISP candidate support now includes motion blur plus defocus through `CandidateImagingModel`.
- Degradation gates cover `motion_plus_defocus`, `low_exposure`, and `screen_refraction_proxy`.
- Phase capture corner proposal/refinement report is emitted from `PhaseObservation` data.
- Real phase route adapter maps route evidence into a real-route-compatible artifact contract.
- RMS summary aggregation combines P0, degradation, corner, real-adapter, and passive sensitivity metrics.
- Passive target sensitivity rehearsal covers checkerboard, ChArUco, and circle-grid synthetic validation under noise levels.
- P1 scorecard aggregates all of the above into one ready/partial decision.

## P1 Experiment

Command:

```bash
uv run camera-calib-lab experiment run \
  --config experiments/definitions/phase_route_p1_scorecard.yaml \
  --output runs/experiments/phase_route_p1_scorecard
```

Result: `ready`

Recommendation: `phase.mono.photometric_candidate_reprojection`

## P1 Gate Results

| Gate | Value | Threshold | Accepted |
| --- | ---: | ---: | --- |
| P0 scorecard ready | `ready` | `ready` | `true` |
| degradation gates ready | `ready` | `ready` | `true` |
| capture corner refinement RMS | `0.000980359335403299` | `0.003` | `true` |
| real phase adapter ready | `ready` | `ready` | `true` |
| passive sensitivity max validation RMS | `0.20569356324169072` | `0.22` | `true` |

## Degradation Results

| Scenario | Photometric validation RMS px | Strict validation RMS px | Improvement ratio | Accepted |
| --- | ---: | ---: | ---: | --- |
| `motion_plus_defocus` | `0.0010781655472534549` | `0.0603511833120163` | `0.017864861765498893` | `true` |
| `low_exposure` | `0.0009849062645483281` | `0.03233456152332585` | `0.030459861465504206` | `true` |
| `screen_refraction_proxy` | `0.000881382207685679` | `0.04787209073061153` | `0.018411191034990337` | `true` |

## Artifacts

The P1 scorecard experiment writes:

- `artifacts/phase_route_p1_scorecard.json`
- `artifacts/phase_route_p1_degradation_gates.json`
- `artifacts/phase_route_p1_corner_report.json`
- `artifacts/phase_route_p1_real_phase_adapter.json`
- `artifacts/phase_route_p1_passive_sensitivity.json`
- `artifacts/phase_route_p1_rms_summary.json`

## Remaining Work Outside P1

These are not P1 code blockers, but they still matter for real deployment:

- Run the real USB-camera phase capture through the route adapter and save hardware evidence.
- Add a deeper full-board intrinsic bundle adjustment stage.
- Add full stereo real-capture route evidence.
- Optimize photometric candidate runtime for larger sweeps.
