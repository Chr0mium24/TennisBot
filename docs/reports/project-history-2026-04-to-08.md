# TennisBot project history: April–August 2026

This report summarizes what was explored and implemented during the project.
It is based on repository histories, checked-in plans and experiment records.
It is an engineering record, not a claim that the physical tennis-catching
robot was completed.

## April — establish an offline vision baseline

Work began in `TennisBotCV` on April 18. The first phase established the basic
shape of an offline computer-vision pipeline:

- image-sequence and video dataset interfaces;
- normalized detector output and tracker inputs;
- offline evaluation summaries;
- manual court calibration with homography-based pixel-to-world mapping;
- a Kalman-filtered projectile predictor;
- video overlays for tracked trajectory and predicted landing position.

By the end of April the project could replay recorded input and visualize a
candidate path from detections to world-coordinate trajectory estimates. This
was a software baseline, not a real robot catch loop.

## May — expand from algorithm prototype to system workspace

May broadened the project across perception, cameras, simulation and the board:

- introduced YOLO-based tennis-ball detection and labeling workflows;
- added offline stereo calibration, stereo matching and 3D reconstruction;
- developed ChArUco capture/calibration fallbacks and camera timing checks;
- built the first React/Three.js `TennisWeb` court simulator;
- connected browser visualization to ROS2/Gazebo through rosbridge;
- added a board-facing web UI, camera preview, recording and service controls;
- explored RK3576/IMX415 camera and deployment constraints;
- organized shared TypeScript scene, ROS and contract packages;
- assembled a local-versus-board runtime architecture.

This month produced the widest integrated prototype. It also revealed that a
single workspace mixed runtime code, experiments, generated assets and board
deployment concerns too tightly.

## June — isolate research areas and rebuild the runtime boundary

June concentrated on calibration quality, trajectory inspection and separating
the large workspace into focused repositories:

- `CameraCalibLab` explored checkerboard, ChArUco, circle-grid and phase-screen
  methods, synthetic rendering, comparison protocols and calibration packages;
- `BallTrajectoryLab` preserved stereo geometry, state estimation, projectile
  prediction and interactive trajectory reports;
- `TennisBallDetectorLab` separated annotation, dataset validation, training,
  evaluation, ONNX/RKNN export and detector-package handoff;
- `BoardCameraConsole` separated board camera preview, recording, deployment
  and service management;
- `TennisWebSim` consolidated the browser simulator, board embed, shared scene
  packages, ROSBridge integration and headless YOLO experiments.

On June 14, the newer `TennisBot` integration repository was initialized. Its
direction was narrower: stable artifact contracts and a production-facing
stereo vision runtime rather than continued ownership of every experiment.

## July — harden camera, YOLO, stereo and ROS tooling

Most recorded engineering activity moved to the new `TennisBot` repository.
The work included:

- unified camera identity, V4L2 controls and mono/stereo frame sources;
- consolidated `camera`, `calib`, `record`, `test`, `yolo` and
  `vision-runtime` Python/uv entry points;
- reusable calibration and detector package contracts;
- stereo pairing, rectification, triangulation and coordinate-frame rules;
- ROS2 raw-target publication through the external control workspace;
- headless and GUI recording, replay and diagnostic paths;
- extensive YOLO small-object, ROI, hard-negative, pseudo-label, copy-paste,
  low-light, teacher/student and input-resolution experiments;
- RK3576 dependency investigation and runtime packaging work;
- a separate `tenniscourt` synthetic renderer and segmentation/keypoint model
  for court-line perception and camera-pose experiments;
- capture-then-analyze and capture-then-control workflows for safer iteration.

The checked-in reports document both successful software changes and negative
or inconclusive experiments. Hardware-dependent items remained open, including
full real-time latency and physical catching validation.

## August — preserve and close the project

No further product development was planned. On August 14 the repositories were
collected into this public archive:

- `TennisBot` was selected as the canonical repository;
- final snapshots of eight related repositories were imported under
  `archive/projects/`;
- the eight original default-branch histories were connected to `main` with
  history-only merges so their April–August commits remained directly visible;
- repository relationships and source revisions were documented;
- the work was released under the MIT License;
- superseded repository histories were attached to `TennisBot/main`, after
  which the standalone repositories were deleted to leave one public archive.

## What the project produced

Although it did not reach a completed autonomous catching demonstration, the
work produced concrete, inspectable engineering artifacts:

- an offline-to-runtime stereo tennis-ball perception pipeline;
- calibration capture, solving, review and packaging tools;
- YOLO annotation, training, evaluation, augmentation and model packaging;
- trajectory reconstruction and landing-prediction experiments;
- browser and ROS/Gazebo simulation interfaces;
- board camera, recording and deployment utilities;
- synthetic court-line data and camera-pose research;
- detailed plans, experiment results, failure analyses and operational notes.

The most important unfinished boundary was the real system loop: synchronized
camera perception, measured chassis pose, target management, motion control and
verified catching behavior on physical hardware.

## Where to look

- [Current production-oriented architecture](../current/architecture.md)
- [Repository archive map](../reference/repository-archive.md)
- [Historical project snapshots](../../archive/README.md)
- [Current status and hardware caveats](../current/status.md)
- [Original worklogs and experiments](../archive/)
