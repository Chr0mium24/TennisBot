# Vision Capture-Then-Control Result

Date: 2026-07-29

## Implemented

- Added `vision-runtime.py capture-task`.
- The command records a fixed-duration stereo clip before starting either the
  vision runtime or `target_manager`.
- After capture, the recorded MKV files are opened by the production
  `VisionRuntimeNode`.
- Replay uses the production YOLO/ROI detector, stereo matcher, field-frame
  transform, trajectory predictor, `/target/raw` publisher, and external
  `target_manager`.
- Replay trajectory timestamps advance at the source video FPS rather than the
  slow offline inference wall-clock rate.
- The first recent real `/robot/chassis_position` pose used by a valid replay
  observation is frozen for the clip.
- Published replay targets use current ROS time so delayed processing alone
  does not make the message stale to the external manager.
- Video EOF cleanly completes the single task, including clips with no valid
  ball observation.
- Camera setup failures also terminate replay tasks instead of hanging.
- The incorrectly added standalone capture/analyze diagnostic command was
  removed; the existing replay diagnostics remain the diagnostic entry point.

## Command

```text
uv run scripts/vision-runtime.py capture-task \
  --task-id 42 \
  --capture-duration 5 \
  --session control_check01
```

## Verification

```text
uv run --project packages/vision-python --extra test \
  pytest packages/vision-python/tests -q
17 passed in 0.12s
```

```text
uv run --project packages/vision-python --extra test \
  env PYTHONPATH=src/tennisbot_vision_runtime \
  pytest src/tennisbot_vision_runtime/tests -q
6 passed in 0.02s
```

The capture-task dry-run confirmed this order:

1. Three-second parallel stereo MJPEG stream-copy capture.
2. External `target_manager` launch.
3. Production vision runtime launch with `video_replay=true`,
   `freeze_chassis_pose=true`, real chassis pose required, and runtime logging
   enabled.

## Hardware Limitation

This host has no `/dev/video0` or `/dev/video2`, no local TennisBot ROS install,
and no configured control workspace at the default path. Real camera capture,
`/target/raw -> /target/managed`, and physical chassis movement were therefore
not executed here. This result verifies implementation and command
orchestration, not the real chassis outcome.
