# Current Project Shortcomings

Date: 2026-06-12

## Purpose

This document records what is still insufficient in the current project state.
It is intentionally about capability and delivery gaps, not about whether the directory tree looks organized.

For the detailed legacy-to-new high-order migration audit, see `docs/high_order_migration_audit_20260612.md`.

## Short Version

The project has a usable rebuilt foundation, but it is not complete at the high-precision calibration level.

Current strengths:

- Standard Python package layout under `src/camera_calib_lab`.
- Plugin registries for targets, detectors, solvers, methods, metrics, and simulators.
- Basic checkerboard, ChArUco, circle-grid, and phase-screen paths.
- Synthetic and rendered smoke experiments.
- Local passive and phase capture apps.
- Runtime package export and verification.
- Hardware status/finalize/audit/complete evidence flow.
- A narrow local ROI phase photometric precision experiment that reaches about `0.000815 px` RMS in synthetic conditions.

Current gaps:

- The highest-precision phase calibration route is not rebuilt as an end-to-end route.
- Several legacy high-order experiments exist only as partial ports or are missing.
- Real-data phase mono/stereo validation is thinner than the old project.
- Readiness, scorecard, route handoff, and aggregate RMS reporting are not equivalent to the old route.

## Main Capability Gaps

| Area | Current state | Why it matters |
| --- | --- | --- |
| Full phase-grid reprojection route | Partial | The project can demonstrate local ROI refinement, but not the full loop from coarse calibration to projected ROI refinement, recalibration, held-out validation, and cross-validation. |
| Full-board photometric optimization | Missing | The old route tested global photometric alignment and grid consistency. The new project does not yet have an equivalent full-board optimizer. |
| Phase reprojection validation sweep | Missing | The new project does not yet prove method improvements across seeds, blur/defocus/motion scenarios, and acceptance-ratio gates. |
| Route readiness and scorecard | Missing in equivalent depth | `diagnostics/readiness.py` and `diagnostics/scorecard.py` are currently not enough to reproduce legacy route gates, blockers, and handoff evidence. |
| Advanced PSF/ISP/screen-refraction studies | Partial | The new simulation layer has basic degradation support, but not the full observed-imaging scenario suite and route-level sensitivity acceptance. |
| Real phase mono/stereo calibration validation | Partial | Generic calibration exists, but phase-specific accepted capture ingestion, fixed-intrinsic held-out validation, cross-validation, decode summaries, and per-pair rejection reports are not equivalent. |
| Phase capture corner refinement | Partial | Basic phase corners and ROI photometric code exist, but not the full captured-session corner proposal/refinement report and overlay diagnostics. |
| Degradation gates | Partial | Hardware artifact checks exist, but the old motion/blur/degradation rejection sweeps are not rebuilt. |
| RMS summary aggregation | Missing | There is no single regenerated numerical route index that combines ROI, multiview, full-board, screen-refraction, and validation sweep outputs. |
| Passive-target sensitivity studies | Partial | Basic passive rendering smokes exist, but not the old ChArUco/circle-grid/warp sensitivity studies. |
| Joint board bundle and robust stereo ball workflows | Partial | Thin refinement helpers exist, but not the old full workflows and reports. |

## What "Not Complete" Means

The project can run useful workflows today, but it cannot yet honestly claim that the old high-precision route has been reproduced.

The key distinction:

- Current project: can execute basic calibration flows and a local photometric precision experiment.
- Desired project: can run a reproducible phase route that proves accuracy through multiview calibration, validation sweeps, degradation gates, readiness reports, and final handoff evidence.

## Recommended Repair Order

1. Rebuild the phase reprojection validation sweep as a standard experiment.
2. Rebuild the full multiview phase-grid reprojection route.
3. Add full-board photometric optimization after the multiview route has measurable outputs.
4. Rebuild route readiness, scorecard, and handoff on top of the new artifact contracts.
5. Add aggregate RMS summary reporting.
6. Then backfill lower-priority passive sensitivity, robust stereo ball, Discocal, and batch-capture utilities.
