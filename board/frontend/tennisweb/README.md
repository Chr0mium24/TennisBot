# TennisWeb board frontend

This is the board-integrated TennisWeb frontend. It is plain source inside the
`TennisBotCV` repository, not a submodule, and it does not include the original
`Tennis_Robot_Chassis` ROS workspace.

## Modes

- Real camera: starts board `/api/tracking/start` with `source=camera`, then
  uses the existing board YOLO, stereo triangulation, Kalman state estimate, and
  landing target prediction.
- Uploaded video: uploads a left/right stereo pair to `/api/tracking/upload`,
  starts tracking with `source=upload`, and publishes predicted landing targets.

The standalone desktop TennisWeb project keeps the browser-side serve simulator.
This board build is real-scene only, so it can run on the RK board with just the
camera/upload tracking controls.

## Commands

```bash
bun install
bun run dev
bun run typecheck
bun run build
```

The production build writes to `../../static/tennisweb`, so boardweb can serve
it from `/tennisweb` with assets under `/static/tennisweb/`.

## Environment

```text
VITE_ROSBRIDGE_URL=ws://localhost:9090
VITE_ROBOT_POSE_TOPIC=/omni3_pose
VITE_TARGET_POSE_TOPIC=/omni3_api/target
```
