# CameraCalibLab Project Overview

Date: 2026-06-11

## Purpose

`CameraCalibLab` is the planned standalone calibration and simulation project.

It should own:

- local camera capture;
- target generation;
- mono and stereo calibration;
- passive and active target detection;
- simulation prediction;
- method comparison experiments;
- runtime calibration package export.

It should not own runtime tracking, board control, inference, or web UI code.

## Hardware Scope

The first hardware target is:

- one local 4K USB camera for mono calibration;
- two local cameras for stereo calibration when available;
- an ordinary monitor/display for active phase targets.

The phase workflow is camera + screen/display. It is not projector-camera calibration. Projector-camera projects may inform the algorithm design, but projector intrinsics and projector extrinsics are not part of the MVP.

## Required Method Scope

The standalone project should support these method families as first-class workflows:

| Method | Mono | Stereo | Purpose |
|---|---:|---:|---|
| Classic checkerboard | Yes | Yes | Baseline passive calibration |
| ChArUco | Yes | Yes | More robust passive calibration and partial-board detection |
| Circle grid | Yes | Optional initially | Dense passive target comparison |
| Active phase screen target | Yes | Yes | Advanced display-based target with simulation support |

## Main Documents

| Document | Role |
|---|---|
| `docs/calibration_project_split_plan.md` | Migration and deletion plan from this repository |
| `docs/calibration_standalone_file_structure.md` | Authoritative initial standalone project structure |
| `docs/experiment_architecture.md` | Experiment layout, reproducibility rules, and run contracts |
| `docs/simulation_architecture.md` | Synthetic data, ground truth, prediction, and sweep design |
| `docs/method_comparison_protocol.md` | Real and simulated method comparison protocol |
| `docs/phase_method_github_survey_20260611.md` | External phase/structured-light reference survey |
| `docs/local_phase_calibration_run_20260611.md` | Current local captured-data calibration result |
| `docs/phase_core_simulation_smoke_20260611.md` | Current phase core and simulation smoke result |

## Execution Order

1. Create the standalone uv Python project scaffold.
2. Add the shared session, result, report, and experiment contracts.
3. Port target definitions and detectors for ChArUco and phase.
4. Add checkerboard as a first-class baseline before deleting calibration from this repo.
5. Port mono/stereo solvers and package export.
6. Port simulation modules and make all simulations write experiment outputs.
7. Port or rebuild OpenCV capture apps for passive and phase targets.
8. Run the comparison protocol on synthetic fixtures first.
9. Run the protocol on local real USB-camera data.
10. Delete board-web calibration only after the standalone project passes the deletion guardrails.

## Design Principle

Experiments are not separate demo scripts. Every calibration, simulation, and method comparison should be runnable through a versioned experiment config and should write:

```text
runs/experiments/<run_id>/
  config.yaml
  manifest.json
  result.json
  summary.md
  artifacts/
```

This keeps real data and simulated data comparable, because both pass through the same target detection, calibration, metric, ranking, and report code.

## First Milestone

The first milestone should prove the architecture, not final accuracy:

- generate a synthetic ChArUco session;
- generate a synthetic phase session;
- run mono calibration on both;
- run stereo calibration on small synthetic pairs;
- compare ChArUco vs phase with the same metric table;
- export a runtime package;
- verify that every run produces `config.yaml`, `result.json`, and `summary.md`.

Only after this milestone should the OpenCV desktop capture app become the main focus.
