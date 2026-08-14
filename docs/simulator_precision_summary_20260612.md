# Simulator Precision Summary

Date: 2026-06-12

This document summarizes the current simulator precision results from `runs/experiments/*/result.json`.

## Passive Board Simulators

| Simulator | Topology | Target / method | Primary precision | Other metrics | Notes |
|---|---:|---|---:|---|---|
| `synthetic` observations | mono | `checkerboard.mono.opencv` | `validation_rms_px = 0.066018` | `accepted_views = 8`, `point_count = 240` | Bypasses image rendering and detector plugins. |
| `synthetic` observations | mono | `charuco.mono.opencv` | `validation_rms_px = 0.066018` | `accepted_views = 8`, `point_count = 240` | Bypasses image rendering and detector plugins. |
| `synthetic_rendered` camera images | mono | `checkerboard.mono.opencv` | `validation_rms_px = 0.633867` | `detection_success_rate = 1.0`, `per_view_rms_max_px = 0.890319` | Full image render plus detector plus solver. |
| `synthetic_rendered` camera images | mono | `charuco.mono.opencv` | `validation_rms_px = 0.919589` | `detection_success_rate = 1.0`, `per_view_rms_max_px = 1.295580` | Full image render plus detector plus solver. |
| `synthetic` observations | stereo | `charuco.stereo.opencv` | `rectification_y_p95_px = 0.208148` | `stereo_rms_px = 0.082798`, `epipolar_rms_px = 0.107537` | Bypasses image rendering and detector plugins. |
| `synthetic_rendered` camera images | stereo | `checkerboard.stereo.opencv` | `rectification_y_p95_px = 0.487937` | `stereo_rms_px = 1.334057`, `epipolar_rms_px = 0.628994` | Full image render plus detector plus stereo solver. |
| `synthetic_rendered` camera images | stereo | `charuco.stereo.opencv` | `rectification_y_p95_px = 0.861770` | `stereo_rms_px = 1.903635`, `epipolar_rms_px = 1.066260` | Full image render plus detector plus stereo solver. |

`circle_grid.mono.opencv` is registered and has target/detector smoke coverage, but it is not currently included in the standard simulator precision experiments, so there is no current calibration RMS result for it.

## Phase Simulators

| Simulator | Route / method | Primary precision | Other metrics | Notes |
|---|---|---:|---|---|
| `synthetic_phase` homography assets | `phase.mono.reprojection.strict` | `decode_center_rms_px = 0.371439` | `decode_p95_px = 0.617402`, `detection_success_rate = 1.0` | Decode smoke only; it does not solve camera intrinsics. |
| `synthetic_rendered_phase` camera session | `phase.mono.reprojection.strict` | `validation_rms_px = 0.358707` | `decode_center_rms_px = 0.368313`, `accepted_views = 6` | Full phase frame render plus real detector plus mono solver. |
| `synthetic_rendered_phase` camera session | `phase.mono.photometric_candidate_reprojection` | `validation_rms_px = 0.318635` | `decode_center_rms_px = 0.282862`, `accepted_views = 6` | Real detector path with source-space ROI photometric refinement and per-point coarse fallback. |
| `synthetic_phase_photometric` local ROI | `phase.mono.reprojection.strict` | `roi_center_rms_px = 0.031433` | `roi_center_p95_px = 0.034269` | Local ROI precision only; not full calibration. |
| `synthetic_phase_photometric` local ROI | `phase.mono.photometric_candidate_reprojection` | `roi_center_rms_px = 0.000815` | `photometric_residual_rms = 0.001838` | This is the `.001 px` local photometric route. |
| `synthetic_phase_reprojection_route` multiview | `phase.mono.reprojection.strict` | `validation_rms_px = 0.023370` | `held_out_validation_rms_px = 0.025485` | Synthetic multiview phase route without photometric refinement. |
| `synthetic_phase_reprojection_route` multiview | `phase.mono.photometric_candidate_reprojection` | `validation_rms_px = 0.001048` | `held_out_validation_rms_px = 0.001066` | Best current full multiview phase calibration route. |
| `synthetic_phase_reprojection_sweep` | `phase.mono.reprojection.strict` | `validation_rms_px = 0.034147` | `calibration_rms_px = 0.033939`, `accepted_runs = 4` | Sweep baseline. |
| `synthetic_phase_reprojection_sweep` | `phase.mono.photometric_candidate_reprojection` | `validation_rms_px = 0.000942` | `calibration_rms_px = 0.000925`, `accepted_runs = 4` | Best current repeated-scenario validation result. |
| `synthetic_phase_fullboard_photometric` | `phase.mono.reprojection.strict` | `grid_validation_image_rms_px = 3.880639` | status `partial` | Coarse full-board baseline fails the P0 gate. |
| `synthetic_phase_fullboard_photometric` | `phase.mono.photometric_candidate_reprojection` | `grid_validation_image_rms_px = 0.404067` | `fullboard_residual_rms = 0.019504` | Direct full-board route result. |
| `synthetic_phase_route_scorecard` P0 | `phase.mono.photometric_candidate_reprojection` | `multiview_validation_rms_px = 0.001066` | `sweep_validation_rms_px = 0.000942`, `fullboard_grid_validation_image_rms_px = 0.110472` | P0 scorecard status `ready`. |
| `synthetic_phase_route_p1_scorecard` P1 | `phase.mono.photometric_candidate_reprojection` | `best_phase_validation_rms_px = 0.001618` | `p1_readiness_score = 1.0` | P1 scorecard status `ready`. |

## Current Read

The cleanest passive camera-rendered board result is checkerboard mono at `0.633867 px`; Charuco is worse in the current rendered smoke at `0.919589 px`.

The best current phase precision is still the photometric route, not the real/rendered full-image decode route:

- Local ROI photometric: `0.000815 px`
- Multiview photometric calibration: `0.001048 px`
- Sweep photometric validation: `0.000942 px`
- Rendered phase full detector route: `0.358707 px`
- Rendered phase full detector with source-space ROI refinement: `0.318635 px`

So the simulator numbers confirm the architecture gap: the real/rendered phase route is now cleanly testable and has a connected ROI refinement stage, but it has not yet reached the `.001 px` synthetic photometric route.
