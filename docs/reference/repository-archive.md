# Repository archive map

Date: 2026-08-14

`TennisBot` is the canonical public archive. Its top-level runtime tree records
the final production-oriented direction. The following repositories record
earlier stages or focused experiments. Their final snapshots are also stored
under [`archive/projects/`](../../archive/projects/).

| Repository | Period | Disposition | Preserved contribution |
| --- | --- | --- | --- |
| [`TennisBot`](https://github.com/Chr0mium24/TennisBot) | Jun–Aug | Canonical archive | Camera and stereo runtime, ROS adapter, recording, calibration and YOLO tooling |
| [`TennisBotCV`](https://github.com/Chr0mium24/TennisBotCV) | Apr–Jun | Archived | Original end-to-end workspace and the earliest offline tracking work |
| [`TennisWeb`](https://github.com/Chr0mium24/TennisWeb) | May | Archived | React/Three.js tennis simulator and ROS/Gazebo bridge |
| [`CameraCalibLab`](https://github.com/Chr0mium24/CameraCalibLab) | Jun | Archived | Calibration target, detector, solver, simulator and comparison experiments |
| [`BallTrajectoryLab`](https://github.com/Chr0mium24/BallTrajectoryLab) | Jun | Archived | Stereo reconstruction, projectile prediction and HTML reports |
| [`BoardCameraConsole`](https://github.com/Chr0mium24/BoardCameraConsole) | Jun | Archived | FastAPI board camera console, frontend, recording and deployment helpers |
| [`TennisBallDetectorLab`](https://github.com/Chr0mium24/TennisBallDetectorLab) | Jun | Archived | Annotation, dataset preparation, YOLO training, ONNX/RKNN and model packaging |
| [`TennisWebSim`](https://github.com/Chr0mium24/TennisWebSim) | Jun | Archived | Browser simulation workspace, shared scene packages and ROSBridge experiments |
| [`tenniscourt`](https://github.com/Chr0mium24/tenniscourt) | Jul | Archived | Synthetic court rendering, segmentation/keypoint training and pose evaluation |

## Interpretation

The repository set represents successive prototypes, splits and consolidations,
not nine independently finished products. In particular:

- `TennisBotCV` was the original integrated workspace.
- The four June lab repositories separated calibration, detector, trajectory,
  board and simulation concerns so they could be explored independently.
- `TennisWebSim` superseded the narrower `TennisWeb` repository.
- The later `TennisBot` repository reassembled the production-facing camera,
  YOLO, stereo and ROS runtime path with simpler command boundaries.
- `tenniscourt` was a separate July investigation into court-line perception
  and camera-pose estimation.

The final state did not demonstrate a complete real-time autonomous catch on
the physical robot. The archive distinguishes implemented software and
recorded experiments from unfinished hardware integration.

## History and licensing

The main archive imports final snapshots under `archive/projects/`. Complete
default-branch histories are additionally attached to `TennisBot/main` using
history-only merges with the `ours` strategy. This preserves the consolidated
tree while making the original commits, dates, authors and hashes reachable in
the canonical repository. The same histories remain independently browsable
in the linked archived repositories.

Original project code is released under the MIT License. Third-party papers,
models, assets, dependencies and the external chassis repository remain
subject to their respective terms.
