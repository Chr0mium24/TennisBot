# Hardware Phase 1080p View001 Detection

Date: 2026-06-12

## Scope

This records the first single-view 1080p hardware phase capture check after
changing `configs/default_phase_capture.yaml` from 3840 x 2160 to 1920 x 1080.

No new real-detector implementation was used in this run. The available
detectors were the current strict and relaxed multi-frequency phase decoders.

## Input

- Session: `captures/local/hardware_phase_session_1080p_view1`
- View: `cam1/view001`
- Frame count: 16
- Captured image size: 1920 x 1080
- Phase target: `phase.screen`
- Pattern: `fringe_xy_multifrequency`
- Grid: 6 x 4
- High pitch: 28 px
- Low frequency multiplier: 4

## Commands

```bash
uv run camera-calib-lab capture detect \
  --session captures/local/hardware_phase_session_1080p_view1 \
  --detector phase.multifrequency_decode \
  --output runs/experiments/hardware_phase_1080p_view1_detect/strict_observations.json

uv run camera-calib-lab capture detect \
  --session captures/local/hardware_phase_session_1080p_view1 \
  --detector phase.multifrequency_decode.relaxed \
  --output runs/experiments/hardware_phase_1080p_view1_detect/relaxed_observations.json
```

## Brightness

Frames are readable and have the expected 1920 x 1080 size.

White-end clipping is still present:

- Minimum white clipping near 252-255: about 5.06%
- Maximum white clipping near 252-255: about 7.47%
- Black clipping near 0-3: about 0%

This is similar to the previous hardware session and is still a likely source of
phase bias.

## Detection Result

Strict and relaxed detectors produced the same point estimates.

- Status: ready
- Accepted views: 1
- Accepted points: 24 / 24
- Mean decode error: 30.2700 px
- Max decode error: 43.2783 px
- Mean phase reference error: 39.9785 source px
- Max phase reference error: 53.4790 source px
- Active screen quad area fraction: 0.5848

Single-view homography residual from target grid to detected image points:

- Homography RMS: 21.8644 px
- Homography mean: 19.6755 px
- Homography max: 32.7639 px

Phase error decomposition in source coordinates:

- Source phase RMS: 41.7724 px
- Source phase mean: 39.9785 px
- Source phase max: 53.4790 px
- X mean: -3.5808 px
- X RMS: 23.6200 px
- X max abs: 35.1942 px
- Y mean: -11.0970 px
- Y RMS: 34.4533 px
- Y max abs: 48.8260 px

The first row of points shows a strong negative y bias:

```text
[
  [26.42, -44.92],
  [17.67, -41.09],
  [-0.10, -42.07],
  [-11.96, -41.12],
  [-25.13, -38.81],
  [-19.90, -41.80]
]
```

## Comparison To Previous 4K Capture

Previous `view003` from `captures/local/hardware_phase_session`:

- Mean phase reference error: 46.3134 source px
- Homography RMS: 32.8454 px

New 1080p `view001`:

- Mean phase reference error: 39.9785 source px
- Homography RMS: 21.8644 px

The 1080p capture improved the numbers, but not enough to indicate a healthy
phase decode. The error is still tens of source pixels.

## Conclusion

This result supports the previous diagnosis:

- The large error is not primarily a view-count problem.
- Moving to native 1080p helps somewhat, but it does not fix the single-view
  phase localization problem.
- The next likely hardware-side checks are exposure/brightness reduction,
  display timing/window scaling, and focus/blur control.
- The next software-side check is still to implement and test real-image
  per-point residual gates and ROI/photometric refinement before claiming the
  hardware path is solved.

One view is enough for this diagnostic. It is not enough for final camera
intrinsic calibration.

## Rerun In Same Output Directory

The session directory `captures/local/hardware_phase_session_1080p_view1` was
re-recorded later with the same name.

Current file timestamps:

- `capture_manifest.json`: 2026-06-12 03:18:14 +0800
- `phase_00.png`: 2026-06-12 03:17:58 +0800
- `phase_15.png`: 2026-06-12 03:18:14 +0800

The re-recorded manifest is still structurally valid:

- Frame sets: 1
- Captured image size: 1920 x 1080
- Frames: 16
- Status: ready

Brightness changed substantially:

- White clipping near 252-255 dropped from about 5%-7% to about 0.00%-0.22%.
- Black clipping near 0-3 increased to about 14.85%-16.93%.

Detection outputs:

- Strict detector status: partial
- Strict accepted views: 0
- Relaxed detector status: ready
- Relaxed accepted views: 1
- Accepted points in relaxed output: 24 / 24
- Strict rejection reason: `phase decode max error 48.908px exceeds gate 48.000px`

Quality metrics for the re-recorded view:

- Mean decode error: 31.4956 px
- Max decode error: 48.9083 px
- Mean phase reference error: 41.7053 source px
- Max phase reference error: 62.7904 source px
- Homography RMS: 28.2190 px
- Homography mean: 24.2805 px
- Homography max: 76.3925 px

Phase error decomposition:

- Source phase RMS: 43.8363 px
- Source phase mean: 41.7053 px
- Source phase max: 62.7904 px
- X RMS: 28.5708 px
- Y RMS: 33.2465 px

The first row of point phase errors remains large:

```text
[
  [26.05, -42.95],
  [24.68, -37.31],
  [7.13, -38.75],
  [-5.54, -40.63],
  [-17.31, -38.46],
  [-17.96, -41.97]
]
```

Updated conclusion:

- Reducing white clipping alone did not fix the phase decode.
- The new recording appears underexposed or black-clipped instead.
- The single-view phase error is still tens of source pixels, so this still does
  not represent a healthy phase capture.
- The next capture attempt should aim for no white clipping and much less black
  clipping, not simply lower exposure.
