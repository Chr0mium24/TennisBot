# CameraCalibLab

CameraCalibLab is a standalone Python/uv project for camera calibration, simulation, method comparison, and runtime calibration package export.

The rebuild is contract-first:

```text
method = target spec + detector + observation builder + solver + metrics + report
```

Legacy code under `legacy/` is retained as an algorithm reference only. New implementation work lives under `src/camera_calib_lab/`.

## Quick Start

```bash
uv sync
uv run pytest
uv run camera-calib-lab plugins list
```

Build the review UI:

```bash
cd frontend/review
bun run build
```

## Current Scope

- local passive capture, audit, and detector handoff;
- checkerboard, ChArUco, and phase-screen target generation;
- detector, solver, method, metric, and simulator registries;
- synthetic, rendered passive, and phase decode experiment contracts;
- runtime package export with JSON and OpenCV YAML;
- TypeScript/Bun artifact review UI.

See [the rebuild architecture](docs/camera_calib_lab_rebuild_architecture_20260611.md) for the implementation plan.
