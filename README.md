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

## Current Scope

- local camera capture contracts;
- passive and active target contracts;
- detector, solver, method, metric, and simulator registries;
- experiment artifact contract;
- future ChArUco, checkerboard, circle-grid, and phase workflows.

See [the rebuild architecture](docs/camera_calib_lab_rebuild_architecture_20260611.md) for the implementation plan.
