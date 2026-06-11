# Rebuild Progress

Date: 2026-06-11

## Completed

- Initialized this directory as a git repository.
- Committed the cleaned seed baseline.
- Added root `uv` Python project metadata.
- Added the first `src/camera_calib_lab/` package skeleton.
- Added typed contracts for cameras, targets, sessions, observations, calibration results, experiment results, and runtime packages.
- Added internal registries for targets, detectors, solvers, methods, metrics, and simulators.
- Added initial built-in plugin ids for checkerboard, ChArUco, circle grid, and phase-screen workflows.
- Added default capture configs and first experiment definition files.

## Current State

The project now has the architectural skeleton needed to port real algorithms without preserving the old workflow-script architecture.

## Next Implementation Slice

1. Port ChArUco target generation and detection into the new target/detector contracts.
2. Implement `mono.opencv_intrinsics` against `ObservationSet`.
3. Generate a synthetic mono fixture and make `synthetic_mono_smoke` write `config.yaml`, `manifest.json`, `result.json`, and `summary.md`.
4. Port phase target asset generation and phase decode behind the `phase.multifrequency_decode` detector id.
