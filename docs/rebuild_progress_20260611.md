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
- Implemented the first real closed loop: synthetic mono observations -> OpenCV mono intrinsics solver -> standard experiment artifacts.

## Current State

The project now has the architectural skeleton needed to port real algorithms without preserving the old workflow-script architecture.

## Verification Results

Commands run on 2026-06-11:

```bash
uv sync
uv run pytest
uv run python -m py_compile $(rg --files -g '*.py' src tests)
uv run camera-calib-lab plugins list
uv run camera-calib-lab experiment run \
  --config experiments/definitions/synthetic_mono_smoke.yaml \
  --output runs/experiments/synthetic_mono_smoke
```

Results:

- `uv sync` completed successfully and generated the root `uv.lock`.
- `uv run pytest` passed: 8 tests.
- `py_compile` passed for all Python files under `src/` and `tests/`.
- `camera-calib-lab plugins list` reported built-in target, detector, solver, method, metric, and simulator ids.
- `synthetic_mono_smoke` wrote `config.yaml`, `manifest.json`, `result.json`, `summary.md`, and method artifacts.
- `synthetic_mono_smoke` status: `ready`.
- Primary metric: `validation_rms_px`.
- Current recommendation: `checkerboard.mono.opencv`.
- Current smoke RMS: `0.06601786012433561 px` for both checkerboard and ChArUco synthetic observation paths.
- `synthetic_stereo_smoke` wrote `config.yaml`, `manifest.json`, `result.json`, `summary.md`, and method artifacts.
- `synthetic_stereo_smoke` status: `ready`.
- Stereo primary metric: `rectification_y_p95_px`.
- Current stereo recommendation: `charuco.stereo.opencv`.
- Current stereo smoke RMS proxy: `0.08279818414547978 px` for both ChArUco and phase synthetic observation paths.
- `camera-calib-lab target generate --target charuco.board` generated a ChArUco PNG and metadata JSON.
- `charuco.opencv` now detects generated ChArUco images and emits an `ObservationSet`.
- `uv run pytest` passed after ChArUco target/detector work: 11 tests.
- `camera-calib-lab target generate --target checkerboard.board` generated a checkerboard PNG and metadata JSON.
- `checkerboard.opencv` now detects generated checkerboard images and emits an `ObservationSet`.
- `uv run pytest` passed after checkerboard target/detector work: 13 tests.
- `rendered_passive_mono_smoke` now generates warped checkerboard and ChArUco images, runs detector plugins, solves mono intrinsics, and writes the standard artifact contract.
- `rendered_passive_mono_smoke` status: `ready`.
- Rendered passive smoke detection success rate: `1.0` for checkerboard and ChArUco.
- Rendered passive smoke validation RMS: `2.4457252715925075 px` for checkerboard and `2.4751411412193693 px` for ChArUco.
- `uv run pytest` passed after rendered passive smoke work: 14 tests.
- Runtime package export now reads an experiment recommendation and writes `package.json`, `calibration.json`, `stereo.json` or `mono.json`, `verification.json`, and `summary.md`.
- `camera-calib-lab package export --run runs/experiments/synthetic_stereo_smoke --output calibration_packages/synthetic_stereo_smoke` completed with status `ready`.
- `camera-calib-lab package verify --package-dir calibration_packages/synthetic_stereo_smoke` accepted the exported package.
- `uv run pytest` passed after runtime package export work: 15 tests.
- Stereo solver now computes explicit bidirectional epipolar point-to-line RMS and rectified y-residual p95 instead of reusing stereo RMS as a proxy.
- Current synthetic stereo explicit metrics: `epipolar_rms_px=0.10753720974694299`, `rectification_y_p95_px=0.20814819335937484`, `stereo_rms_px=0.08279818414547978`.

## Next Implementation Slice

1. Port ChArUco target generation and detection into the new target/detector contracts.
2. Implement `mono.opencv_intrinsics` against `ObservationSet`.
3. Generate a synthetic mono fixture and make `synthetic_mono_smoke` write `config.yaml`, `manifest.json`, `result.json`, and `summary.md`.
4. Port phase target asset generation and phase decode behind the `phase.multifrequency_decode` detector id.

Updated next slice:

1. Port ChArUco target image generation and OpenCV detection into `targets/charuco.py` and `detection/charuco.py`.
2. Add rendered synthetic passive images so detector plugins are exercised instead of bypassed.
3. Port phase target asset generation and phase decode behind `phase.multifrequency_decode`.
4. Replace the current stereo RMS proxy metrics with explicit epipolar and rectification residual computations.
5. Add runtime package export from the synthetic stereo result.

Updated next slice:

1. Add a rendered ChArUco synthetic session path so `synthetic_mono_smoke` can exercise `charuco.opencv` instead of only synthetic observations.
2. Add ChArUco multi-view image warping for detector-backed mono calibration.
3. Port phase target asset generation and phase decode behind `phase.multifrequency_decode`.
4. Add runtime package export from the synthetic stereo result.
5. Replace the current rendered passive homography smoke with a camera-model rendered passive smoke that has stronger ground-truth comparability.

Updated next slice:

1. Port phase target asset generation and phase decode behind `phase.multifrequency_decode`.
2. Add detector-backed stereo passive smoke using paired rendered views.
3. Port phase target asset generation and phase decode behind `phase.multifrequency_decode`.
4. Start local OpenCV capture app only after detector-backed synthetic routes remain green.
5. Add stronger package formats such as OpenCV YAML once stereo package semantics settle.
