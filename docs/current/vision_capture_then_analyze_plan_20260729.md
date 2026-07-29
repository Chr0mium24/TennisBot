# Vision Capture-Then-Analyze Plan

Date: 2026-07-29

## Goal

Add one diagnostic command that immediately records a short full-rate stereo
clip, then runs the existing offline YOLO and stereo triangulation pipeline
after capture completes.

This mode is for visual algorithm validation only. It must not start
`target_manager`, publish `/target/raw`, or claim real-time catching
validation.

## Scope

- Add `scripts/vision-diagnostic.py capture-analyze`.
- Capture both cameras with the existing ffmpeg/MJPEG stream-copy recorder.
- Analyze every captured pair with the existing `test.py replay stereo`
  implementation.
- Preserve the raw recording, per-frame detections, triangulated camera-frame
  points, candidate rejection diagnostics, overlay video, and summary.
- Support dry-run command inspection and common model/calibration/inference
  overrides.
- Document the command and add focused tests for command construction and
  output-session discovery.

## Verification

- Run the new script tests through the `packages/vision-python` uv project.
- Run the existing vision CLI and offline replay tests.
- Run a dry-run of the complete capture/analyze command.
- Record results in a Markdown result document.
