# Standalone Calibration Project File Structure

Date: 2026-06-11

## Decision

The standalone project name is:

```text
CameraCalibLab
```

The Python package name is:

```text
camera_calib_lab
```

The project is a Python/uv project. It should not contain a web frontend, FastAPI backend, or board-control service.

## Hardware Scope

The first hardware target is one or two cameras plus an ordinary monitor/display used as an active phase target.

This is not a projector-camera calibration project in the MVP. The display window generates patterns, but the solver only estimates camera mono/stereo parameters and method diagnostics.

## Top-Level Tree

```text
CameraCalibLab/
  pyproject.toml
  README.md
  uv.lock
  .gitignore
  configs/
    default_phase_capture.yaml
    default_charuco_capture.yaml
    default_checkerboard_capture.yaml
    simulation_prediction.yaml
  docs/
    architecture.md
    capture_workflow.md
    calibration_methods.md
    experiment_architecture.md
    simulation_prediction.md
    simulation_architecture.md
    method_comparison_protocol.md
    comparison_benchmarks.md
    package_format.md
  src/
    camera_calib_lab/
      __init__.py
      cli.py
      commands/
      app/
      capture/
      targets/
      detection/
      solvers/
      simulation/
      experiments/
      comparison/
      diagnostics/
      imaging/
      io/
      reports/
      packaging/
      utils/
  tests/
    unit/
    integration/
    fixtures/
  experiments/
    definitions/
    presets/
  captures/
    .gitkeep
  runs/
    .gitkeep
  calibration_packages/
    .gitkeep
```

## Source Package Tree

```text
src/camera_calib_lab/
  __init__.py
  cli.py

  commands/
    __init__.py
    target.py
    capture.py
    calibrate.py
    simulate.py
    experiment.py
    compare.py
    package.py
    inspect.py

  app/
    __init__.py
    phase_capture_app.py
    passive_capture_app.py
    review_app.py
    display_windows.py
    keyboard.py
    overlay.py

  capture/
    __init__.py
    camera_device.py
    camera_settings.py
    session_layout.py
    phase_capture.py
    passive_capture.py
    synchronized_pair.py
    frame_quality.py
    audit.py

  targets/
    __init__.py
    checkerboard.py
    charuco.py
    circle_grid.py
    phase_schema.py
    phase_render.py
    phase_assets.py
    phase_generator.py
    physical_size.py

  detection/
    __init__.py
    checkerboard_detect.py
    charuco_detect.py
    circle_grid_detect.py
    phase_decode.py
    phase_corners.py
    subpixel.py
    quality.py

  solvers/
    __init__.py
    mono.py
    stereo.py
    rectification.py
    reprojection.py
    bundle_adjustment.py
    robust_ball_refine.py

  simulation/
    __init__.py
    camera_model.py
    display_model.py
    board_pose.py
    pose_plan.py
    render_passive.py
    render_phase.py
    imaging_chain.py
    synthetic_session.py
    ground_truth.py
    phase_pattern.py
    grid_reprojection.py
    fullboard_photometric.py
    pose_coverage.py
    prediction.py

  experiments/
    __init__.py
    registry.py
    config.py
    runner.py
    sweep.py
    result_schema.py
    report.py

  comparison/
    __init__.py
    mono_methods.py
    stereo_methods.py
    phase_patterns.py
    pose_coverage.py
    metrics.py
    ranking.py

  diagnostics/
    __init__.py
    stability.py
    residuals.py
    scorecard.py
    readiness.py
    algorithm_matrix.py

  imaging/
    __init__.py
    psf.py
    isp.py
    degradation.py
    screen_refraction.py
    observed.py

  io/
    __init__.py
    json_io.py
    image_io.py
    session_io.py
    manifest_io.py

  reports/
    __init__.py
    markdown.py
    overlays.py
    plots.py
    html_review.py

  packaging/
    __init__.py
    export.py
    verify.py
    opencv_yaml.py
    runtime_package.py

  utils/
    __init__.py
    geometry.py
    math_utils.py
    timing.py
    paths.py
```

## Responsibilities

### `commands/`

Thin CLI adapters only. They parse command arguments and call library functions. They should not contain algorithms.

Expected command groups:

```text
target
capture
calibrate
simulate
experiment
compare
package
inspect
```

### `app/`

OpenCV desktop applications and UI helpers.

This is where fullscreen target display, USB camera preview, keyboard handling, and one-line capture logs live.

No FastAPI. No browser UI. No TypeScript.

### `capture/`

Camera/session mechanics:

- `cv2.VideoCapture` device ownership;
- capture settings;
- single camera sessions;
- stereo pair sessions;
- phase frame round capture;
- passive target image capture;
- frame quality/audit checks.

### `targets/`

Target definitions and asset generation:

- checkerboard;
- ChArUco;
- circle grid;
- active phase target schema/render/assets.

### `detection/`

Image-to-observation extraction:

- checkerboard corners;
- ChArUco corners/ids;
- circle grid centers;
- phase decode and phase corner proposal;
- subpixel refinement;
- detection quality metrics.

### `solvers/`

Actual calibration math:

- mono intrinsics;
- stereo extrinsics;
- rectification;
- reprojection diagnostics;
- bundle adjustment;
- optional robust ball stereo refinement.

### `simulation/`

Synthetic generation and prediction:

- camera/board pose generation;
- passive target rendering;
- active phase rendering;
- imaging chain simulation;
- phase pattern benchmark;
- grid reprojection benchmark;
- fullboard photometric benchmark;
- pose coverage prediction.

### `experiments/`

Config-driven experiment execution:

- experiment definition validation;
- deterministic seeds and sweep expansion;
- shared run directory creation;
- real and synthetic dataset orchestration;
- result schema writing;
- markdown experiment reports.

### `comparison/`

Method comparison and ranking:

- mono: checkerboard vs ChArUco vs circle grid vs phase;
- stereo: checkerboard vs ChArUco vs phase;
- phase pattern comparison;
- strict vs relaxed phase gates;
- pose coverage sensitivity.

### `packaging/`

Export and verify runtime calibration packages. This is the only contract a downstream runtime vision project should need.

## Test Tree

```text
tests/
  unit/
    test_targets_checkerboard.py
    test_targets_charuco.py
    test_targets_phase.py
    test_detection_checkerboard.py
    test_detection_charuco.py
    test_detection_phase_decode.py
    test_solvers_mono.py
    test_solvers_stereo.py
    test_imaging_chain.py
    test_package_verify.py

  integration/
    test_cli_target.py
    test_cli_capture_audit.py
    test_cli_calibrate_mono.py
    test_cli_calibrate_stereo.py
    test_cli_simulate.py
    test_cli_experiment.py
    test_cli_compare.py
    test_route_fixture.py
    test_package_export.py

  fixtures/
    checkerboard/
    charuco/
    circle_grid/
    phase_manifest/
    phase_session_small/
    stereo_session_small/

  experiments/
    test_experiment_config.py
    test_experiment_smoke.py
    test_synthetic_mono_compare.py
```

## Data Layout

Captured data:

```text
captures/
  session001/
    manifest.json
    capture_plan.json
    left/
      view001/
        phase_00.jpg
        phase_01.jpg
      view002/
    right/
      view001/
      view002/
```

Passive target data:

```text
captures/
  checkerboard_session001/
    left/
      view001.jpg
      view002.jpg
    right/
      view001.jpg
      view002.jpg
```

Run outputs:

```text
runs/
  session001/
    capture_audit/
      result.json
      summary.md
    mono_left/
      result.json
      summary.md
    mono_right/
      result.json
      summary.md
    stereo/
      result.json
      summary.md
    comparison/
      result.json
      summary.md

  experiments/
    20260611_phase_pattern_sweep/
      config.yaml
      manifest.json
      result.json
      summary.md
      artifacts/
        overlays/
        plots/
        failed_cases/
```

Exported runtime package:

```text
calibration_packages/
  session001/
    package.json
    left_intrinsics.json
    right_intrinsics.json
    stereo_calibration.json
    opencv_stereo.yml
    verification/
      result.json
      summary.md
```

## CLI Shape

```bash
uv run camera-calib-lab target generate-phase
uv run camera-calib-lab target generate-checkerboard
uv run camera-calib-lab target generate-charuco

uv run camera-calib-lab capture phase
uv run camera-calib-lab capture passive
uv run camera-calib-lab capture audit
uv run camera-calib-lab capture validate-view

uv run camera-calib-lab calibrate mono
uv run camera-calib-lab calibrate stereo

uv run camera-calib-lab simulate phase-pattern
uv run camera-calib-lab simulate grid-reprojection
uv run camera-calib-lab simulate fullboard-photometric
uv run camera-calib-lab simulate predict

uv run camera-calib-lab experiment run
uv run camera-calib-lab experiment sweep

uv run camera-calib-lab compare mono
uv run camera-calib-lab compare stereo
uv run camera-calib-lab compare phase-patterns

uv run camera-calib-lab package export
uv run camera-calib-lab package verify
```

## Migration Mapping From Current Repository

| Current Path | New Path |
|---|---|
| `packages/tennisbotcv/src/tennisbotcv/calibration/targets/charuco.py` | `targets/charuco.py` |
| `packages/tennisbotcv/src/tennisbotcv/calibration/targets/phase_*` | `targets/phase_*` |
| `packages/tennisbotcv/src/tennisbotcv/calibration/detection/phase_decode.py` | `detection/phase_decode.py` |
| `packages/tennisbotcv/src/tennisbotcv/calibration/imaging/*` | `imaging/*` |
| `packages/tennisbotcv/src/tennisbotcv/calibration/optimization/camera_calibration.py` | `solvers/mono.py` and `solvers/reprojection.py` |
| `packages/tennisbotcv/src/tennisbotcv/calibration/workflows/real_*` | `solvers/` plus `commands/calibrate.py` |
| `packages/tennisbotcv/src/tennisbotcv/calibration/workflows/phase_capture_*` | `capture/`, `detection/phase_corners.py`, and `commands/capture.py` |
| `packages/tennisbotcv/src/tennisbotcv/calibration/workflows/phase_*_rehearsal.py` | `simulation/` and `commands/simulate.py` |
| Current ad hoc experiment commands | `experiments/`, `comparison/`, and `commands/experiment.py` |
| `packages/tennisbotcv/src/tennisbotcv/calibration/diagnostics/*` | `diagnostics/*` |
| `packages/tennisbotcv/src/tennisbotcv/calibration/workflows/phase_package_*` | `packaging/*` |
| `scripts/calibration/calibration_cli.py` | `cli.py` plus `commands/*` |
| `board/frontend/src/calibration.ts` | delete after `app/phase_capture_app.py` exists |
| `board/backend/app.py` calibration endpoints | delete after standalone capture app exists |

## Explicit Non-Goals

- No web page for calibration in the new project.
- No FastAPI server for local calibration capture.
- No board runtime controls in the calibration project.
- No tracking/inference logic in the calibration project.
- No projector-camera calibration in the MVP.
- No projector intrinsic/extrinsic solver unless a dedicated projector workflow is added later.

## First Scaffold Commit Should Create

```text
pyproject.toml
README.md
configs/
docs/
src/camera_calib_lab/
tests/
experiments/definitions/
experiments/presets/
captures/.gitkeep
runs/.gitkeep
calibration_packages/.gitkeep
```

The first scaffold should include importable empty modules and a minimal CLI help command, but no algorithm migration yet.
