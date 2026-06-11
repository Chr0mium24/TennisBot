# High-Order Migration Audit

Date: 2026-06-12

## Scope

This audit compares the legacy high-order calibration workflows against the rebuilt `camera_calib_lab` architecture.
The count below is by capability block, not by legacy file count. A capability block can span several legacy scripts.

The rebuilt project already has the plugin architecture shell, standard contracts, target/detector/method registries, capture apps, synthetic/passive/phase smoke experiments, reports, package export, and hardware validation gates. That does not mean all legacy high-precision rehearsal and route-validation workflows are migrated.

## Summary Count

- Mostly ported high-order blocks: 4
- Not fully ported high-order blocks: 13
- Of the 13 incomplete blocks:
  - P0 critical for the phase-calibration accuracy route: 4
  - P1 important for reliability and auditability: 6
  - P2 useful but less central to the current phase route: 3

## 2026-06-12 P0 Update

The original P0 phase-route gaps have now been rebuilt as a synthetic route-level artifact chain:

- full multiview phase-grid reprojection loop: implemented as `phase_grid_reprojection_route`;
- phase reprojection validation sweep: implemented as `phase_reprojection_validation_sweep`;
- first full-board/global photometric route stage: implemented as `phase_fullboard_photometric_route`;
- route-level scorecard/readiness/handoff: implemented as `phase_route_scorecard`.

The P0 scorecard result is `ready`, with `route_readiness_score=1.0`.

Remaining gaps are now P1/P2 and real-hardware evidence layers, especially real captured phase mono/stereo route ingestion, degradation gates, RMS aggregation, and deeper full-board PSF/ISP plus intrinsic bundle adjustment.

## 2026-06-12 P1 Update

The P1 phase-route code and synthetic evidence layer are now implemented as `phase_route_p1_scorecard`.

Implemented P1 items:

- advanced PSF/ISP candidate support with motion-plus-defocus;
- degradation gates for motion-plus-defocus, low exposure, and a screen-refraction proxy;
- phase capture corner proposal/refinement report from `PhaseObservation`;
- real phase route adapter contract;
- RMS summary aggregation;
- passive target sensitivity rehearsal for checkerboard, ChArUco, and circle grid.

The P1 scorecard result is `ready`, with `p1_readiness_score=1.0`.

Remaining work is now outside the P1 code layer: physical hardware evidence, deeper full-board intrinsic bundle adjustment, and P2 auxiliary workflows.

## Mostly Ported Blocks

| Capability block | Current status | New-project evidence |
| --- | --- | --- |
| Basic plugin architecture and standard artifact flow | Mostly ported | `registries/`, `contracts/`, `pipelines/`, experiment result/manifest/report artifacts |
| Basic passive mono/stereo and phase decode paths | Mostly ported | checkerboard, ChArUco, circle-grid, phase strict/relaxed detectors and method ids |
| Local OpenCV capture apps and hardware gates | Mostly ported | `capture passive-gui`, `capture phase-gui`, `hardware status/finalize/audit/complete` |
| Local ROI defocus-aware phase photometric candidate precision | Mostly ported, but narrow | `phase.mono.photometric_candidate_reprojection`, `phase_photometric_precision.yaml`; validates ROI center refinement, not full calibration route |

## Incomplete High-Order Blocks

| Priority | Capability block | Legacy reference | Current status | What is missing |
| --- | --- | --- | --- | --- |
| P0 | Full multiview phase-grid reprojection loop | `phase_grid_reprojection_rehearsal.py` | Partial | Coarse calibration -> projected ROI -> photometric refinement for all board control points -> recalibration -> held-out/CV metrics is not rebuilt as a first-class experiment. |
| P0 | Full-board/global photometric optimization | `phase_fullboard_photometric_rehearsal.py` | Missing | Full-frame residual optimization, coarse-to-fine homography refinement, grid-consistency validation, and full-board candidate selection are not ported. |
| P0 | Phase reprojection validation sweep | `phase_reprojection_validation_sweep.py` | Missing | Multi-seed/scenario sweep comparing baseline, fringe photometric, and PSF/ISP candidate methods with acceptance ratios is not ported. |
| P0 | Route-level preflight/readiness/scorecard/handoff | `phase_route_preflight.py`, `phase_route_handoff.py`, `phase_route_runner.py`, `diagnostics/readiness.py`, `diagnostics/scorecard.py` | Missing in equivalent depth | New `readiness.py` and `scorecard.py` are currently schema stubs. The old route gate matrix, blocker/action generation, source completeness checks, and handoff report are not rebuilt. |
| P1 | Advanced PSF/ISP/screen-refraction model suite | `imaging/psf.py`, `imaging/isp.py`, `imaging/observed.py`, `imaging/screen_refraction.py`, `imaging_chain_sensitivity.py` | Partial | New simulation has blur/noise/gamma/JPEG/screen-refraction basics and ROI photometric candidates, but not the full observed-model scenario set, motion-plus-defocus candidate fitting, full sensitivity gates, or screen-refraction acceptance route. |
| P1 | Real phase mono/stereo calibration with held-out and CV validation | `real_mono_calibration.py`, `real_stereo_calibration.py` | Partial | Generic calibrate/compare exists, but the old phase-specific accepted-capture ingestion, fixed-intrinsic held-out validation, cross-validation, decode summary tables, and per-pair rejection details are not equivalent. |
| P1 | Phase capture corner proposal and photometric corner refinement | `phase_capture_corners.py` | Partial | `detection/phase/corners.py` and photometric ROI code exist, but not the full captured-session corner proposal/refinement report and overlay-style diagnostics. |
| P1 | Degradation rejection gates and motion/blur stress evidence | `phase_degradation_gate.py`, motion-related sweep logic | Partial | Hardware validation checks artifacts, but the old degradation gate sweeps that prove rejection policy under motion/blur/ISP stress are not rebuilt. |
| P1 | RMS and route-summary aggregation | `reports/rms_summary.py` | Missing | No equivalent summary that aggregates local ROI, multiview, full-board, screen-refraction, and validation sweep outputs into one numerical route index. |
| P1 | Passive-target advanced rehearsals and sensitivity studies | `charuco_rehearsal.py`, `circle_grid_rehearsal.py`, `board_warp_sensitivity.py`, `warped_board_image_rehearsal.py`, `charuco_pair_review.py` | Partial | Basic rendered passive smokes exist; the legacy warp/sensitivity/refinement studies and pair-review reports are not rebuilt. |
| P2 | Joint board bundle adjustment and board deformation refinement | `joint_board_bundle_adjustment.py` | Partial | `solvers/refinement/bundle_adjustment.py` is a thin OpenCV intrinsic re-run with a guess, not the old joint board/pose/deformation refinement workflow. |
| P2 | Robust stereo ball calibration workflow and HTML report | `robust_stereo_ball_calibration.py`, `reports/robust_stereo_html.py` | Partial | `solvers/refinement/robust_ball.py` only masks residual outliers. The old label/video ingestion, RANSAC-like extrinsic search, fixed-baseline refinement, and static HTML report are not ported. |
| P2 | External/auxiliary route tools | `discocal_integration.py`, `stereo_pair_extraction.py`, `phase_capture_batch.py`, `phase_capture_batch_builder.py` | Partial or missing | Basic session layout exists, but Discocal integration, stereo pair extraction, and batch capture planning/building are not equivalent. |

## Practical Meaning

The current codebase is not "done" at the high-order calibration level.

What is done: the new architecture can run basic mono/stereo/phase experiments, capture real frames, produce standard artifacts, export packages, and now demonstrate local defocus-aware ROI precision down to about `0.000815 px` RMS in the dedicated synthetic ROI experiment.

What is not done: the old project's highest-precision phase route was not just the ROI center estimator. It also had multiview reprojection loops, full-board photometric optimization, multi-scenario validation sweeps, route readiness gates, and aggregate reporting. Those are the important missing pieces if the target is to reproduce the old `~0.001 px`-class route as an auditable calibration workflow rather than a single local synthetic measurement.

## Recommended Next Order

1. Port `phase_reprojection_validation_sweep` as a new experiment definition/source path, because it converts the ROI photometric precision result into route-level evidence.
2. Port the full multiview `phase_grid_reprojection` loop and make it emit standard experiment artifacts.
3. Port full-board photometric optimization only after the multiview loop is measurable, because it is heavier and easier to overfit.
4. Rebuild route scorecard/readiness/handoff on top of the new artifact contracts.
5. Add RMS summary aggregation after the P0 experiments exist in the new artifact shape.
