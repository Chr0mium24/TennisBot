# WebSim Camera Baseline Adjustment - 2026-06-15

## Goal

Set the TennisWebSim stereo camera baseline to 2.8 cm for the browser simulator
and its simulated vision pipeline.

## Previous State

- `ROBOT_CAMERA_MOUNTS` placed the wide camera at `x = -0.28 m`, `z = 0.46 m`.
- `ROBOT_CAMERA_MOUNTS` placed the tele camera at `x = 0.28 m`, `z = 0.50 m`.
- The horizontal separation was `0.56 m`.
- The 3D optical-center distance was about `0.561 m` because the cameras also
  differed by `0.04 m` on `z`.

## Change

- Added `ROBOT_CAMERA_BASELINE_M = 0.028`.
- Moved the camera centers to `x = +/-0.014 m`.
- Put both camera centers at the shared center line `y = 0.50 m`, `z = 0.48 m`.
- Exposed the baseline in the TennisWeb camera extrinsics readout.
- Reduced the visible camera body geometry so the two camera markers do not
  overlap at the smaller physical baseline.

## Expected Effect

The simulated stereo projection and triangulation now use a 2.8 cm optical
center baseline. Lateral and height rig offsets still translate both cameras
together and do not change the baseline.
