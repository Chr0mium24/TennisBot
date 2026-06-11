# CameraCalibLab Rebuild Architecture

Date: 2026-06-11

## Decision

`CameraCalibLab` should be rebuilt as a contract-first, config-driven calibration and simulation project.

The old calibration code should be treated as an algorithm reference, not as the architecture to preserve. The new architecture should be organized around stable data contracts and composable method plugins:

```text
method = target spec + detector + observation builder + solver + metrics + report
```

This means pluginization belongs at the method and implementation boundary. It should not be a loose collection of scripts, and it should not force every target family to have a duplicated solver file when the mathematical solver is the same.

## Project Boundary

The standalone project owns:

- local camera capture;
- target generation;
- passive and active target detection;
- mono calibration;
- stereo calibration;
- simulation and prediction;
- method comparison;
- diagnostics and reports;
- runtime calibration package export.

The standalone project does not own:

- board control;
- FastAPI board web;
- browser calibration UI;
- YOLO training or inference;
- tennis ball tracking;
- runtime robotics or ROS behavior.

The phase workflow is camera plus ordinary monitor/display. The display is an active target source, not a projector to be calibrated in the MVP.

## Architectural Shape

The main dependency direction should be:

```text
commands
  -> pipelines / experiments
    -> registries / method specs
      -> targets / detection / solvers / metrics
        -> contracts / io / utils
```

Lower layers must not import higher layers.

`commands/` parse arguments and call library functions. They do not contain algorithms.

`pipelines/` orchestrate common user operations such as capture, detect, calibrate, compare, simulate, and package export.

`experiments/` run versioned experiment configs and always write the standard experiment artifact set.

`targets/`, `detection/`, `solvers/`, `simulation/`, and `metrics/` contain reusable implementations.

`methods/` defines user-facing calibration methods by composing lower-level plugins.

## Target And Implemented Tree

This tree is the target architecture and is now also the shape of the implemented project. Some contracts are grouped in the module that owns their lifecycle; for example `FrameSet` lives in `contracts/session.py` with `CaptureSession` instead of a separate `contracts/frames.py`.

```text
CameraCalibLab/
  pyproject.toml
  README.md
  uv.lock
  .gitignore

  configs/
    default_checkerboard_capture.yaml
    default_charuco_capture.yaml
    default_phase_capture.yaml
    default_stereo_capture.yaml

  docs/
    camera_calib_lab_rebuild_architecture_20260611.md
    experiment_architecture.md
    simulation_architecture.md
    method_comparison_protocol.md
    hardware_validation_protocol_20260611.md
    completion_audit_20260611.md
    rebuild_progress_20260611.md

  experiments/
    definitions/
      synthetic_mono_smoke.yaml
      synthetic_stereo_smoke.yaml
      mono_method_compare.yaml
      stereo_method_compare.yaml
      phase_pattern_sweep.yaml
      pose_coverage_sweep.yaml
    presets/
      synthetic_fast.yaml
      synthetic_strict.yaml
      local_4k_usb_camera.yaml

  src/
    camera_calib_lab/
      __init__.py
      cli.py

      commands/
        __init__.py
        calibrate.py
        capture.py
        compare.py
        detect.py
        experiment.py
        hardware.py
        inspect.py
        package.py
        plugins.py
        simulate.py
        target.py

      contracts/
        __init__.py
        status.py
        camera.py
        target.py
        session.py
        observations.py
        calibration.py
        experiment.py
        package.py

      registries/
        __init__.py
        base.py
        loader.py
        targets.py
        detectors.py
        solvers.py
        methods.py
        metrics.py
        simulators.py

      methods/
        __init__.py
        base.py
        mono/
          checkerboard_opencv.py
          charuco_opencv.py
          circle_grid_opencv.py
          phase_reprojection.py
        stereo/
          checkerboard_opencv.py
          charuco_opencv.py
          phase_reprojection.py
        phase_gates.py

      targets/
        __init__.py
        base.py
        checkerboard.py
        charuco.py
        circle_grid.py
        phase/
          __init__.py
          schema.py
          render.py
          assets.py
          generator.py
          physical_size.py

      detection/
        __init__.py
        base.py
        quality.py
        subpixel.py
        checkerboard.py
        charuco.py
        circle_grid.py
        phase/
          __init__.py
          decode.py
          corners.py
          gates.py
          photometric.py

      solvers/
        __init__.py
        base.py
        common/
          __init__.py
          opencv_flags.py
          reprojection.py
          validation.py
          stability.py
        mono/
          __init__.py
          opencv_intrinsics.py
        stereo/
          __init__.py
          opencv_extrinsics.py
          rectification.py
        refinement/
          __init__.py
          bundle_adjustment.py
          robust_ball.py

      capture/
        __init__.py
        devices.py
        settings.py
        frame_quality.py
        session_layout.py
        mono_session.py
        stereo_session.py
        phase_sequence.py
        passive_session.py
        audit.py

      app/
        __init__.py
        phase_capture_app.py
        passive_capture_app.py
        review_app.py
        display_windows.py
        keyboard.py
        overlay.py

      simulation/
        __init__.py
        base.py
        camera_model.py
        display_model.py
        pose_plan.py
        render_passive.py
        render_phase.py
        imaging_chain.py
        synthetic_session.py
        ground_truth.py
        prediction.py

      pipelines/
        __init__.py
        calibration_pipeline.py
        capture_pipeline.py
        comparison_pipeline.py
        detection_pipeline.py
        experiment_pipeline.py
        hardware_pipeline.py
        inspect_pipeline.py
        simulation_pipeline.py
        package_pipeline.py
        plugin_pipeline.py
        target_pipeline.py

      experiments/
        __init__.py
        config.py
        registry.py
        runner.py
        sweep.py
        result_schema.py
        report.py

      comparison/
        __init__.py
        base.py
        split.py
        metrics.py
        ranking.py
        tables.py

      diagnostics/
        __init__.py
        residuals.py
        stability.py
        coverage.py
        scorecard.py
        readiness.py
        hardware_validation.py

      reports/
        __init__.py
        markdown.py
        plots.py
        overlays.py
        html_review.py

      packaging/
        __init__.py
        export.py
        verify.py
        opencv_yaml.py
        runtime_package.py

      io/
        __init__.py
        json_io.py
        yaml_io.py
        image_io.py
        session_io.py
        manifest_io.py

      utils/
        __init__.py
        geometry.py
        math_utils.py
        timing.py
        paths.py

  tests/
    unit/
    integration/
    fixtures/

  captures/
    .gitkeep
  runs/
    .gitkeep
  calibration_packages/
    .gitkeep
```

## Core Contracts

The contracts are more important than the directory names. These should be typed dataclasses or Pydantic models with explicit JSON serialization.

Required contracts:

| Contract | Purpose |
|---|---|
| `CameraSpec` | Camera resolution, intrinsics guess, distortion model, device metadata. |
| `StereoRigSpec` | Left/right camera identity and stereo baseline assumptions. |
| `TargetSpec` | Checkerboard, ChArUco, circle grid, or phase target definition. |
| `FrameSet` | One passive image or one phase frame sequence for a view. |
| `CaptureSession` | Immutable real or synthetic capture layout. |
| `ObservationSet` | Object points, image points, ids, quality, and view metadata. |
| `MonoCalibrationResult` | Intrinsics, distortion, per-view poses, metrics, diagnostics. |
| `StereoCalibrationResult` | Extrinsics, E/F, rectification, stereo metrics, diagnostics. |
| `ValidationResult` | Held-out and cross-validation metrics. |
| `ComparisonResult` | Method rows, rankings, failures, caveats, recommendation. |
| `ExperimentResult` | Standard experiment status, metrics, artifacts, summary fields. |
| `RuntimePackage` | Exported calibration package with verification metadata. |

Every artifact should include:

- `schema_version`;
- `created_at`;
- `status`;
- `config`;
- `inputs`;
- `metrics`;
- `diagnostics`;
- `artifacts`;
- `caveats`.

## Plugin Model

Use an internal plugin registry first. External `entry_points` can come later.

Plugin types:

| Plugin Type | Examples | Responsibility |
|---|---|---|
| Target plugin | checkerboard, charuco, circle_grid, phase_screen | Define geometry, render/generate assets, validate target config. |
| Detector plugin | checkerboard.opencv, charuco.opencv, phase.multifrequency_decode, phase.multifrequency_decode.relaxed | Convert frames into observations and quality diagnostics. |
| Solver plugin | mono.opencv_intrinsics, stereo.opencv_extrinsics | Solve camera parameters from normalized observations. |
| Method plugin | charuco.mono.opencv, phase.stereo.reprojection | Compose target, detector, solver, gates, metrics, defaults. |
| Metric plugin | validation_rms, epipolar_rms, pose_coverage | Compute comparable metrics from results. |
| Simulator plugin | synthetic_session, phase_pattern_sweep | Generate synthetic sessions or prediction runs. |
| Exporter plugin | opencv_yaml, runtime_json | Export and verify calibration packages. |

This is the key architecture point:

```text
checkerboard mono, ChArUco mono, and circle-grid mono can all use the same generic mono solver
after their detectors produce normalized object/image observations.
```

So `solvers/` should be split by mathematical topology and solve type, not by every target family. Target-specific behavior usually belongs in `targets/`, `detection/`, or `methods/`.

Good:

```text
detection/charuco.py
detection/phase/decode.py
solvers/mono/opencv_intrinsics.py
solvers/stereo/opencv_extrinsics.py
methods/mono/charuco_opencv.py
methods/stereo/phase_reprojection.py
```

Avoid:

```text
solvers/charuco_mono.py
solvers/checkerboard_mono.py
solvers/circle_grid_mono.py
```

Target-specific solver files are allowed only when the mathematical solve really differs, not just because the input target differs.

## Registry And Loader

Each registry should be typed and small.

```text
registries/
  loader.py
  targets.py
  detectors.py
  solvers.py
  methods.py
  metrics.py
  simulators.py
```

`loader.py` imports built-in modules once:

```text
load_builtin_plugins()
  -> imports target plugins
  -> imports detector plugins
  -> imports solver plugins
  -> imports method plugins
  -> validates duplicate ids
```

All public lookup should use ids:

```text
target: charuco.board
detector: charuco.opencv
solver: mono.opencv_intrinsics
method: charuco.mono.opencv
metric: validation_rms_px
```

`compare` and `experiment` should primarily use method ids. Lower-level commands can expose detector and solver ids for debugging.

## Method Specs

A method is a first-class composition, not just a solver name.

Example:

```yaml
id: charuco.mono.opencv
topology: mono
target:
  type: charuco
detector:
  id: charuco.opencv
solver:
  id: mono.opencv_intrinsics
validation:
  split: deterministic_holdout
metrics:
  - detection_success_rate
  - calibration_rms_px
  - validation_rms_px
  - pose_coverage_score
```

Phase example:

```yaml
id: phase.stereo.reprojection.strict
topology: stereo
target:
  type: phase_screen
detector:
  id: phase.multifrequency_decode
gates:
  id: phase.strict_capture_gate
solver:
  id: stereo.opencv_extrinsics
metrics:
  - decode_center_rms_px
  - decode_p95_px
  - stereo_rms_px
  - rectification_y_p95_px
```

This keeps method comparison fair because all methods expose the same result shape even when their detection steps differ.

## Session And Observation Flow

Real and synthetic sessions should share the same downstream flow.

```text
CaptureSession
  -> FrameSet(s)
  -> DetectorPlugin
  -> ObservationSet
  -> SolverPlugin
  -> CalibrationResult
  -> MetricPlugin(s)
  -> Report / Package / Comparison
```

Synthetic sessions additionally write ground truth:

```text
captures/synthetic/<session_id>/
  manifest.json
  session.yaml
  ground_truth/
    camera_left.json
    camera_right.json
    stereo_extrinsics.json
    target.json
    poses.json
    observations.json
  left/
  right/
```

Real sessions should be immutable under `captures/`. Detections, overlays, calibration outputs, and comparison reports should go under `runs/`.

## Image Data Flow

Images should not flow directly into solvers. Images flow into detectors first. Detectors produce normalized observations, and solvers consume observations.

The primary flow is:

```text
camera or simulation frames
  -> capture session
  -> frame quality / audit
  -> detector
  -> ObservationSet
  -> solver
  -> validation / metrics
  -> report / comparison / package
```

### Real Capture Input

Real capture is owned by `capture/` and `app/`:

```text
app/phase_capture_app.py
app/passive_capture_app.py
capture/devices.py
capture/mono_session.py
capture/stereo_session.py
capture/phase_sequence.py
capture/passive_session.py
capture/session_layout.py
```

Passive target sessions should write one image per view:

```text
captures/local/<session_id>/
  session.yaml
  manifest.json
  left/
    view001/
      image.png
      metadata.json
    view002/
      image.png
      metadata.json
```

Stereo passive sessions add a matching `right/` tree with the same view names.

Phase target sessions should write a frame sequence per view:

```text
captures/local/<session_id>/
  session.yaml
  manifest.json
  left/
    view001/
      phase_00.png
      phase_01.png
      phase_02.png
      metadata.json
```

Stereo phase sessions add a matching `right/` tree with the same view names.

### Synthetic Input

Synthetic sessions are generated by:

```text
simulation/synthetic_session.py
simulation/render_passive.py
simulation/render_phase.py
simulation/imaging_chain.py
simulation/ground_truth.py
```

Synthetic sessions must use the same downstream capture layout as real sessions, plus ground truth:

```text
captures/synthetic/<session_id>/
  session.yaml
  manifest.json
  ground_truth/
    camera_left.json
    camera_right.json
    stereo_extrinsics.json
    target.json
    poses.json
    observations.json
  left/
  right/
```

Solvers and detectors should not read `ground_truth/` during normal runs. Ground truth is used only by metrics and validation after detection and solving.

### Quality And Audit Stage

Frame and session checks live in:

```text
capture/frame_quality.py
capture/audit.py
```

This stage checks:

- frame existence;
- image size consistency;
- exposure and clipping;
- dynamic range;
- blur or sharpness proxy;
- passive single-image view validity;
- phase frame sequence completeness;
- stereo left/right view pairing.

Audit outputs go under `runs/`, not back into immutable `captures/`:

```text
runs/experiments/<run_id>/
  result.json
  summary.md
  artifacts/
    failed_cases/
    tables/capture_audit.csv
```

### Detection Stage

Detection converts frames into observations.

Passive detectors:

```text
detection/checkerboard.py
detection/charuco.py
detection/circle_grid.py
detection/subpixel.py
detection/quality.py
```

Phase detectors:

```text
detection/phase/decode.py
detection/phase/corners.py
detection/phase/gates.py
detection/phase/photometric.py
```

The detector output is an `ObservationSet`:

```text
ObservationSet
  target_type
  topology
  image_size
  views[]
    view_id
    frame_paths
    object_points
    image_points
    ids
    quality
    accepted
    rejection_reason
```

Detection artifacts should be written as:

```text
runs/experiments/<run_id>/
  artifacts/
    observations/
      left_observations.json
      right_observations.json
    overlays/
      view001_detected.png
    tables/
      detection_summary.csv
      failed_views.csv
```

### Solver Stage

Solvers consume `ObservationSet` data. They should not depend on whether the observations came from checkerboard, ChArUco, circle grid, phase capture, or simulation.

Mono solving:

```text
solvers/mono/opencv_intrinsics.py
solvers/common/reprojection.py
solvers/common/validation.py
solvers/common/stability.py
```

Stereo solving:

```text
solvers/stereo/opencv_extrinsics.py
solvers/stereo/rectification.py
solvers/common/reprojection.py
solvers/common/validation.py
```

Optional refinement:

```text
solvers/refinement/bundle_adjustment.py
solvers/refinement/robust_ball.py
```

Solver outputs are typed results:

```text
MonoCalibrationResult
StereoCalibrationResult
ValidationResult
```

Calibration artifacts should include:

```text
runs/experiments/<run_id>/
  result.json
  summary.md
  artifacts/
    residuals.csv
    per_view_errors.csv
    rectification_preview.png
```

### Method Flow

Users and experiments should select methods, not raw solver files.

Example mono ChArUco flow:

```text
method: charuco.mono.opencv
  -> targets/charuco.py
  -> detection/charuco.py
  -> solvers/mono/opencv_intrinsics.py
  -> comparison/metrics.py
  -> reports/markdown.py
```

Example stereo phase flow:

```text
method: phase.stereo.reprojection.strict
  -> targets/phase/schema.py
  -> targets/phase/render.py
  -> detection/phase/decode.py
  -> detection/phase/gates.py
  -> solvers/stereo/opencv_extrinsics.py
  -> solvers/stereo/rectification.py
  -> comparison/metrics.py
  -> reports/markdown.py
```

## Experiment Contract

Every experiment must write:

```text
runs/experiments/<run_id>/
  config.yaml
  manifest.json
  result.json
  summary.md
  artifacts/
    overlays/
    plots/
    failed_cases/
    tables/
```

All experiment runners should follow this pipeline:

1. Validate config.
2. Resolve method ids through registries.
3. Build or load dataset.
4. Run detection.
5. Run calibration or simulation task.
6. Compute metrics.
7. Rank methods when applicable.
8. Write artifacts.
9. Write `result.json`.
10. Write `summary.md`.

No experiment should be a standalone one-off script with private output fields.

## GUI Scope

The project should have a local GUI, but GUI work should follow the core architecture instead of leading it.

Do not rebuild the board-web calibration UI in the MVP. The first GUI should be a local OpenCV/Qt-style desktop workflow because it can own camera devices deterministically and can coordinate fullscreen display targets with frame capture.

The MVP GUI modules are:

```text
app/passive_capture_app.py
app/phase_capture_app.py
app/review_app.py
app/display_windows.py
app/keyboard.py
app/overlay.py
```

### Passive Capture App

`app/passive_capture_app.py` is for checkerboard, ChArUco, and circle grid capture.

It should provide:

- camera preview;
- capture key handling;
- view naming;
- basic frame quality feedback;
- target detection overlay preview;
- save into the standard `captures/local/<session_id>/` layout.

It should not run final calibration inside the GUI. It writes a session that the CLI or experiment runner can consume.

### Phase Capture App

`app/phase_capture_app.py` works with `app/display_windows.py`.

It should provide:

- fullscreen active phase target display;
- camera preview;
- synchronized phase frame capture;
- view naming;
- frame sequence completeness checks;
- one-line capture logs;
- save into the standard phase session layout.

The app should control the camera directly through `capture/devices.py` and should not depend on browser MJPEG preview or FastAPI routes.

### Review App

`app/review_app.py` is for inspection, not core solving.

It should show:

- detection overlays;
- accepted and rejected views;
- residual summaries;
- high-error views;
- optional manual exclude/include flags saved as review metadata.

Review output should be a separate artifact or session annotation. Raw captures remain immutable.

### GUI Build Order

Build order:

1. Session contracts and layout.
2. Detectors and observation artifacts.
3. Mono/stereo solvers.
4. Experiment and comparison outputs.
5. Passive capture GUI.
6. Phase capture GUI.
7. Review GUI.

This keeps the GUI as a capture and review surface. It does not become the architecture.

## CLI Surface

The CLI should be stable and config-first:

```bash
uv run camera-calib-lab target generate --target charuco.board --output runs/targets/charuco_board.png
uv run camera-calib-lab target inspect --target charuco.board --path runs/targets/charuco_board.png
uv run camera-calib-lab capture passive --config configs/default_checkerboard_capture.yaml --output captures/local/session001
uv run camera-calib-lab capture phase-gui --config configs/default_phase_capture.yaml --output captures/local/phase001
uv run camera-calib-lab detect run --session captures/local/session001 --method checkerboard.mono.opencv
uv run camera-calib-lab calibrate run --session captures/local/session001 --method checkerboard.mono.opencv
uv run camera-calib-lab compare mono --config experiments/definitions/mono_method_compare.yaml
uv run camera-calib-lab compare stereo --config experiments/definitions/stereo_method_compare.yaml
uv run camera-calib-lab experiment run --config experiments/definitions/synthetic_mono_smoke.yaml
uv run camera-calib-lab package export --run runs/experiments/local_stereo_method_compare
uv run camera-calib-lab inspect review --artifact runs/experiments/local_stereo_method_compare/result.json
```

Convenience flags are fine, but every important command should be reproducible from a saved config.

## Migration Order

1. Create the standalone `uv` project scaffold.
2. Add `contracts/`, `registries/`, and `io/` before porting algorithms.
3. Add target, detector, solver, method, and metric base interfaces.
4. Implement built-in registry loader.
5. Port ChArUco target/detector and generic mono/stereo OpenCV solvers.
6. Add checkerboard as the baseline method before expanding advanced phase work.
7. Port phase target rendering, phase decoding, and phase gates.
8. Add synthetic session generation with ground truth.
9. Implement `method = target + detector + solver` comparison pipeline.
10. Make the first milestone pass:
    - synthetic ChArUco session;
    - synthetic phase session;
    - mono calibration on both;
    - stereo calibration on small synthetic pairs;
    - ChArUco vs phase comparison;
    - package export and verify;
    - `config.yaml`, `result.json`, and `summary.md` for every run.
11. Port local OpenCV capture apps only after the synthetic architecture is stable.
12. Delete or archive legacy code after parity tests pass.

## Testing Strategy

Unit tests:

- contracts serialize and validate;
- registries reject duplicate ids;
- detectors work on small deterministic fixtures;
- solvers recover known synthetic intrinsics/extrinsics;
- metrics compute stable values.

Integration tests:

- CLI config validation;
- synthetic session generation;
- mono calibration run artifact contract;
- stereo calibration run artifact contract;
- method comparison artifact contract;
- package export and verify.

Experiments:

- slower, source-backed evidence;
- always produce `summary.md`;
- used for claims about method quality, not just code correctness.

## Design Consequences

The new architecture should not ask "where do I put `charuco_stereo.py`?" first.

It should ask:

1. What target spec is used?
2. What detector produces observations?
3. What observation schema is produced?
4. What generic or specialized solver consumes that schema?
5. What metrics make this method comparable?
6. What artifacts prove the result?

That framing keeps the project extensible without turning `solvers/` or `workflows/` into another script dump.
