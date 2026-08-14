# TennisWebSim

> [!NOTE]
> This repository is archived and no longer maintained. Its final snapshot is
> preserved in the public [TennisBot archive](https://github.com/Chr0mium24/TennisBot),
> together with an April–August 2026 project history.

TennisWebSim is the standalone TypeScript workspace for browser simulation,
ROSBridge integration, and shared Three.js tennis scene components.

It was split out from `/home/cr/Codes/TennisBotCV` so the main project can
consume built simulation artifacts instead of owning the simulation frontend
source directly.

## Workspace Layout

```text
apps/
  tennisweb/       Full simulation and ROSBridge workbench
  board-embed/     Smaller board-facing TennisWeb shell
  vision-yolo-service/ Backend detection stream service
packages/
  tennis-contracts/
  tennis-ros/
  tennis-scene/
Tennis_Robot_Chassis/ Omni3 ROS2/Gazebo workspace for local backend simulation
```

## Development

Use `bun`:

```bash
bun install
bun run typecheck
bun run build:tennisweb
bun run build:board-embed
```

Run the full simulator:

```bash
bun run dev:tennisweb
```

Run the full browser + Gazebo + ROSBridge helper from the TennisWeb app:

```bash
cd apps/tennisweb
bun run dev:all
```

Run the same helper with Gazebo Classic in backend-only/headless mode:

```bash
cd apps/tennisweb
bun run dev:all --headless-gazebo
```

Or start only the headless Gazebo/control stack:

```bash
cd apps/tennisweb
bash scripts/start-gazebo-headless.bash
```

`apps/tennisweb/scripts/set_ros_env.bash` auto-detects the vendored
`Tennis_Robot_Chassis` workspace. To use another ROS workspace, set
`OMNI3_WS=/path/to/omni3_ws`.

Run a headless YOLO experiment without opening a visible browser:

```bash
bun run experiment:headless --config experiments/headless-yolo.example.json
```

The command starts the backend YOLO service by default, sends deterministic
synthetic camera frames through the `/vision/frame` API, and writes exported
experiment data under the configured `outputDir`.

Run the backend YOLO frame service for online `backend-yolo` mode:

```bash
cd apps/vision-yolo-service
uv sync
uv run tennis-vision-yolo --host 0.0.0.0 --port 8765
```

Or from the repository root after `uv sync` has been run once in
`apps/vision-yolo-service`:

```bash
bun run dev:yolo-service
```

Then open TennisWeb, switch the `视觉` tab to `后端 YOLO`, and enable `YOLO 推理`.
The service receives frames from either the simulated camera previews or real
video mode. For real YOLO inference, start the service with
`uv sync --extra yolo` and `TENNIS_YOLO_MODEL=/path/to/best.pt`.

## Migrated Sources

- `web/tennisweb` -> `apps/tennisweb`
- `board/frontend/tennisweb` -> `apps/board-embed`
- `packages/tennis-contracts` -> `packages/tennis-contracts`
- `packages/tennis-ros` -> `packages/tennis-ros`
- `packages/tennis-scene` -> `packages/tennis-scene`
- `TennisWeb/Tennis_Robot_Chassis` -> `Tennis_Robot_Chassis`

## Artifact Contract

The project should export static frontend packages for consumers:

- full simulator build from `apps/tennisweb/dist`
- board embed build from `dist/board-embed`
- a `manifest.json` recording version, build command, and source commit
