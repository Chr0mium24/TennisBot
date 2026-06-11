# Calibration Simulation Architecture

Date: 2026-06-11

## Goal

Simulation should predict calibration behavior before collecting lots of real data.

It should answer:

- which target and method should be tried first;
- which phase pattern is likely to survive blur, exposure, and screen artifacts;
- how many views are needed;
- which camera/target poses are missing;
- whether real captured results are worse than expected.

## Hardware Model

The MVP hardware model is camera + ordinary monitor/display.

The display is a pattern source. It is not solved as a projector. The simulation can include display resolution, pixel pitch, brightness falloff, gamma, and screen refraction terms, but it should not include projector intrinsics or projector-camera extrinsics in the MVP.

## Simulation Layers

Use layered simulation so simple tests stay fast and complex sweeps stay explainable.

| Layer | Input | Output | Use |
|---|---|---|---|
| Geometry only | camera model, target points, poses | ideal 2D observations | solver tests and pose coverage |
| Rendered target | target schema and pose | synthetic image | detector tests |
| Imaging chain | rendered image plus degradation | degraded image | robustness sweeps |
| Full session | camera pair, targets, pose plan | session directory | end-to-end calibration tests |
| Prediction report | real or synthetic session summary | readiness and expected error | capture planning |

## Source Package Modules

The standalone project should keep simulation code in focused modules:

```text
src/camera_calib_lab/simulation/
  camera_model.py
  display_model.py
  target_pose.py
  pose_plan.py
  render_passive.py
  render_phase.py
  imaging_chain.py
  synthetic_session.py
  ground_truth.py
  phase_pattern.py
  pose_coverage.py
  prediction.py
```

`ground_truth.py` should own the exact parameters used to generate synthetic observations and images. Solvers and detectors should never read ground truth directly during normal runs.

## Ground Truth Contract

Every synthetic run should save:

```text
ground_truth/
  camera_left.json
  camera_right.json
  stereo_extrinsics.json
  display.json
  target.json
  poses.json
  observations.json
```

Calibration outputs are compared against this directory after the run.

## Synthetic Session Layout

Synthetic sessions should use the same layout as real sessions:

```text
captures/synthetic/<session_id>/
  manifest.json
  ground_truth/
  left/
    view001/
      phase_00.png
      phase_01.png
    view002/
  right/
    view001/
    view002/
```

Passive sessions use one image per view. Phase sessions use a frame sequence per view.

This keeps downstream detection, calibration, comparison, and package export identical for real and synthetic data.

## Imaging Chain

The initial imaging chain should support:

| Factor | Why |
|---|---|
| Gaussian blur / PSF | lens defocus and display-camera blur |
| motion blur | hand movement or unstable target/camera |
| exposure scale | under/over exposure |
| gamma | display and camera response mismatch |
| sensor noise | USB camera noise |
| compression | saved JPEG artifacts |
| screen refraction | screen cover/glass distortion sensitivity |
| rolling shutter approximation | future optional stress test |

Each factor should be configurable and recorded in `manifest.json`.

## Simulation Commands

Implemented CLI:

```bash
uv run camera-calib-lab simulate session \
  --config experiments/presets/synthetic_fast.yaml \
  --output captures/synthetic/fast001

uv run camera-calib-lab simulate phase-pattern \
  --config experiments/definitions/phase_pattern_sweep.yaml \
  --output runs/experiments/phase_pattern_sweep

uv run camera-calib-lab simulate pose-coverage \
  --config experiments/definitions/pose_coverage_sweep.yaml \
  --output runs/experiments/pose_coverage_sweep

uv run camera-calib-lab simulate predict \
  --session captures/local/session001 \
  --output runs/experiments/local_session_prediction
```

## Prediction Flow

`simulate predict` should not invent a calibration result. It should estimate risk before or after capture:

1. Read camera/display/target assumptions.
2. Read existing session pose and detection summaries when available.
3. Simulate nearby pose, blur, exposure, and noise conditions.
4. Estimate expected decode RMS, calibration RMS, and failure probability.
5. Compare real metrics against simulated expectations.
6. Recommend missing poses or better target settings.

## Phase Pattern Experiments

Phase-pattern simulation should compare:

- circular phase target;
- horizontal/vertical sinusoidal fringe;
- multi-frequency phase;
- phase plus binary/gray-code unwrap helpers;
- photometric fullboard variants.
- defocus-aware fringe photometric candidate fitting, including PSF/ISP model selection for local ROI center refinement.

Primary metrics:

- decoded center RMS;
- ROI center RMS after photometric refinement;
- p95 decode error;
- invalid pixel/view rate;
- calibration RMS after corner extraction;
- failure cases under blur/exposure/noise.

## Pose Coverage Experiments

Pose coverage simulation should vary:

- number of views;
- board/display distance;
- tilt range;
- roll range;
- target location in image;
- stereo baseline;
- left/right synchronization error.

Outputs should include a `pose_coverage_score` and concrete recommendations, for example:

```text
Need more high-tilt views in the upper-left image region.
Need at least 4 more stereo pairs with the target near image edges.
```

## Real vs Simulated Check

Every real dataset should be comparable to a synthetic prediction run:

```text
runs/experiments/local_session_prediction/
  predicted.json
  actual.json
  delta.json
  summary.md
```

The important question is not whether simulation is perfect. The question is whether simulation explains the failure modes well enough to guide the next capture.
