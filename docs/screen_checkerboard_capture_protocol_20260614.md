# Screen Checkerboard Capture Protocol

Date: 2026-06-14

## Purpose

Use a traditional checkerboard displayed on a monitor as a passive calibration target, then capture it with the USB camera through the existing passive checkerboard route.

This is a useful control experiment for separating camera/exposure/detector problems from the phase-display route. It should be easier to detect than phase fringes because the image contains hard geometric corners. A printed rigid board or glass/metal target is still preferred for final metrology because a monitor introduces subpixel structure, display scaling risk, glare, and possible geometric assumptions about the screen plane.

## Current Route

The route is already supported by the project:

- target: `checkerboard.board`
- detector: `checkerboard.opencv`
- solver: `checkerboard.mono.opencv`
- capture UI: `capture passive-gui`
- captured frames: `captures/local/screen_checkerboard_session_1080p/cam1/viewXXX/image.png`

The new `configs/checkerboard_capture_1080p.yaml` keeps the capture metadata aligned with a 1920x1080 USB camera.

## Generate The Display Target

```bash
uv run camera-calib-lab target generate \
  --target checkerboard.board \
  --output runs/targets/screen_checkerboard_1080p.png \
  --square-px 130 \
  --margin-px 40
```

This produces a 9x6 inner-corner checkerboard image of 1380x990 pixels. Open it on the monitor at 100% scale and fullscreen or presentation mode. Avoid image-viewer zoom-to-fit if it resamples the pixels.

For mono intrinsics, the default `square_length_m=0.025` affects pose scale but not the reprojection RMS or focal estimate in pixels. For stereo baseline or metric pose, replace the target scale with the real monitor square size before treating metric outputs as physical units.

## Capture

```bash
uv run camera-calib-lab capture passive-gui \
  --config configs/checkerboard_capture_1080p.yaml \
  --output captures/local/screen_checkerboard_session_1080p \
  --views 12 \
  --device 0
```

In the preview window, adjust focus, exposure, and target pose first. Press Space to save each view. Press `q` or Esc to finish early.

Capture multiple poses: center, left/right/up/down, near/far, and tilted views. A single view can validate detection, but it is not enough evidence for a stable intrinsic calibration.

## Audit And Calibrate

```bash
uv run camera-calib-lab capture audit \
  --session captures/local/screen_checkerboard_session_1080p \
  --output runs/experiments/screen_checkerboard_session_1080p_audit.json

uv run camera-calib-lab calibrate run \
  --session captures/local/screen_checkerboard_session_1080p \
  --method checkerboard.mono.opencv \
  --output runs/calibrations/screen_checkerboard_session_1080p
```

Optional method report:

```bash
uv run camera-calib-lab compare mono \
  --session captures/local/screen_checkerboard_session_1080p \
  --methods checkerboard.mono.opencv \
  --output runs/experiments/screen_checkerboard_session_1080p_compare
```

## Capture Notes

- Keep screen brightness below clipping; white squares should not saturate.
- Lock focus and exposure if the camera driver allows it.
- Keep the checkerboard flat on the display and remove cursor, windows, overlays, and notifications.
- Use large squares; if the whole board is too large, reduce distance before reducing square size.
- If detection is unstable, first inspect saved `image.png` frames for blur, glare, scaling blur, or cut-off corners.
