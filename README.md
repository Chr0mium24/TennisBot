# CameraCalibLab

> [!NOTE]
> This repository is archived and no longer maintained. Its final snapshot is
> preserved in the public [TennisBot archive](https://github.com/Chr0mium24/TennisBot),
> together with an April–August 2026 project history.

CameraCalibLab is a standalone Python/uv project for camera calibration, simulation, method comparison, and runtime calibration package export.

The rebuild is contract-first:

```text
method = target spec + detector + observation builder + solver + metrics + report
```

Legacy code under `legacy/` is retained as an algorithm reference only. New implementation work lives under `src/camera_calib_lab/`.

## Quick Start

```bash
uv sync
uv run pytest -q
uv run camera-calib-lab plugins list
```

Test and build the review UI:

```bash
cd frontend/review
bun test
bun run build
```

## Current Scope

- local passive capture, audit, and detector handoff;
- checkerboard, ChArUco, circle-grid, and phase-screen target generation and inspection;
- detector, solver, method, metric, and simulator registries;
- synthetic, rendered passive, phase decode, and defocus-aware phase photometric precision experiment contracts;
- default capture config contract coverage;
- first-class `simulate session`, `simulate phase-pattern`, `simulate pose-coverage`, and `simulate predict` CLI surfaces;
- first-class `calibrate run`, `compare mono`, and `compare stereo` CLI surfaces;
- config validation and CLI surface contract tests for the documented command groups;
- hardware protocol CLI contract coverage for the final real-camera evidence commands and flags;
- runtime package export with JSON and OpenCV YAML;
- runtime package contract coverage for mono and stereo exports;
- TypeScript/Bun artifact review UI with `inspect review` manifest output;
- architecture-boundary guards for command adapters, pipelines, mono/stereo plugin topology, method data flow, GUI scope, and legacy isolation;
- capped, resizable passive camera preview with MJPG/FPS camera requests that keeps saved frames at source resolution;
- artifact-only hardware validation gates through `hardware finalize`, `hardware audit`, and `hardware complete`.

Current automated verification passes `uv run pytest -q` with 185 tests plus the Bun review UI tests/build. A 3-view real phase-screen capture has been audited, detected, calibrated, and compared under ignored local artifacts; the remaining completion blocker is an accepted full real USB-camera/display hardware bundle produced by the hardware validation protocol.

Generated captures, runs, and calibration packages live under ignored artifact roots (`captures/`, `runs/`, and `calibration_packages/`) so real hardware evidence can be produced locally without committing large output files.

## Documentation

- [Rebuild architecture](docs/camera_calib_lab_rebuild_architecture_20260611.md): target architecture, plugin boundaries, and image data flow.
- [Experiment architecture](docs/experiment_architecture.md): experiment contracts and artifact layout.
- [Simulation architecture](docs/simulation_architecture.md): synthetic camera/display validation design.
- [Method comparison protocol](docs/method_comparison_protocol.md): fair method comparison rules and required migration comparisons.
- [Hardware validation protocol](docs/hardware_validation_protocol_20260611.md): real USB-camera evidence and final completion gate.
- [Completion audit](docs/completion_audit_20260611.md): current rebuild status and remaining blocker.
- [Rebuild progress](docs/rebuild_progress_20260611.md): implementation log and latest verification results.
