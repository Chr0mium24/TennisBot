# Historical project snapshots

This directory preserves the final snapshots of the repositories used during
the April–August 2026 TennisBot effort. It exists for historical review. Code
under `archive/projects/` is not part of the current runtime and is not
maintained or validated as one integrated build.

Each snapshot was imported with a squash subtree. The source default-branch
histories are connected to the canonical repository through history-only merge
commits, so the original April–August commits, dates, authors and hashes are
reachable from `TennisBot/main` without changing the consolidated file tree.
The eight standalone source repositories were deleted after this preservation
was verified; `TennisBot` is now the sole canonical repository.

| Snapshot | Source revision | Role in the work |
| --- | --- | --- |
| [`TennisBotCV`](projects/TennisBotCV/) | `a6c9c5ec4f7ebd4d06033da0acdc69e2855d19eb` | Original integrated CV, calibration, board and YOLO workspace |
| [`TennisWeb`](projects/TennisWeb/) | `b42014624a2e6b3d01f4f60e6f1e8dd95d683b5e` | First browser and ROS/Gazebo simulator |
| [`CameraCalibLab`](projects/CameraCalibLab/) | `178a8626ad896f951857d3d670dc153c5a03dcaf` | Calibration methods, simulation and comparison laboratory |
| [`BallTrajectoryLab`](projects/BallTrajectoryLab/) | `40669113a4d822369b74f88835f76bf84a717b3f` | Offline stereo trajectory reconstruction and reporting |
| [`BoardCameraConsole`](projects/BoardCameraConsole/) | `3cbfdf2b2df1c81e353cfc1cec812a2373dda64b` | Board camera, recording and service console |
| [`TennisBallDetectorLab`](projects/TennisBallDetectorLab/) | `b57c95880c382fdaf657d1b50e3f989e12d38712` | YOLO annotation, training, evaluation and RKNN handoff |
| [`TennisWebSim`](projects/TennisWebSim/) | `16bf479f50da32e62dc4dec930fb6eac6a0108d9` | Consolidated browser simulator and ROSBridge workspace |
| [`tenniscourt`](projects/tenniscourt/) | `6d71e54c14657c308c623c664960bb5ce5d3117c` | Synthetic tennis-court line generation and pose experiments |

The archive contains duplicated implementations, generated frontend assets,
model files and research material because fidelity to the final repository
snapshots was preferred over producing a new maintainable dependency graph.
The external `Tennis_Robot_Chassis` entry in the web projects remains a pointer
to `yikechunsun/omni3_ws`; its contents were not vendored.

See the [project history](../docs/reports/project-history-2026-04-to-08.md)
for the chronological summary and the [repository map](../docs/reference/repository-archive.md)
for provenance and final status.
