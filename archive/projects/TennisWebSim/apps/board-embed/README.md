# TennisWeb board frontend

This is the board-integrated TennisWeb frontend. It is plain source inside the
`TennisBotCV` repository, not a submodule, and it does not include the original
`Tennis_Robot_Chassis` ROS workspace.

## Runtime

The standalone desktop TennisWeb project keeps the browser-side serve simulator.
This board build is a real-scene shell for the RK board: it renders the shared
Three.js court and subscribes to robot pose through rosbridge. The old board
OpenCV tracking/upload API has been removed from the board backend, so this app
does not start camera tracking or publish landing targets by itself.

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
