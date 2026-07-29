# Vision Capture-Then-Control Plan

Date: 2026-07-29

## Goal

Add a real ROS/chassis test mode that keeps the robot stationary while a short
stereo clip is recorded, then replays that clip through the production vision
runtime and publishes `/target/raw` through the real `target_manager` control
chain.

Processing latency is intentionally ignored in this mode. It validates the
vision-to-control behavior, but it is not a real-time catching test.

## Runtime Rules

- Do not start the vision node or `target_manager` until raw capture finishes.
- Replay must use the production detector, stereo matcher, coordinate mapping,
  trajectory predictor, `/target/raw` publisher, and real chassis pose input.
- Freeze the first valid chassis pose for the replay. Otherwise chassis motion
  caused by early replay targets would incorrectly move later recorded ball
  observations.
- Use source-video frame timing for trajectory fitting.
- Stamp published targets with current ROS time so the external manager does
  not reject them solely because offline processing is slow.
- Stop the single task cleanly at video EOF, including clips with no valid
  observation.
- Keep normal live-camera runtime behavior unchanged.

## Interface

```text
uv run scripts/vision-runtime.py capture-task \
  --task-id 42 \
  --capture-duration 5 \
  --session control_check01
```

## Verification

- Add launcher tests for capture-task command construction and required safety
  invariants.
- Add pure tests for recording session resolution.
- Run the vision Python test suite and launcher dry-run.
- Run ROS package tests where the local ROS environment permits.
- Record exact limitations when real cameras or the chassis workspace are not
  available.
