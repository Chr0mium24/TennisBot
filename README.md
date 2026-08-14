# BoardCameraConsole

> [!NOTE]
> This repository is archived and no longer maintained. Its final snapshot is
> preserved in the public [TennisBot archive](https://github.com/Chr0mium24/TennisBot),
> together with an April–August 2026 project history.

BoardCameraConsole is the standalone board-side camera console for preview,
recording, downloads, service management, and deployment helpers.

It was split out from `/home/cr/Codes/TennisBotCV` so the main repository can
act as a lightweight integration shell instead of owning the board web
application source.

## Scope

- FastAPI board backend
- Camera preview and dual-camera recording pipelines
- Snapshot and recording file management
- systemd service status/actions/logs
- Board frontend pages built with TypeScript and Bun
- Board deployment and hardware helper scripts
- Standalone stereo recording utility scripts
- Hardware camera check scripts

Out of scope:

- Detector labeling/training
- Camera calibration capture/solve
- Trajectory experiment/report generation
- TennisWebSim React/Three source ownership

## Development

Use `uv` for Python:

```bash
uv sync
uv run pytest
uv run python -m board.backend.run_server
```

Use `bun` for the frontend:

```bash
cd board/frontend
bun install
bun run build
```

By default the board frontend consumes `/home/cr/Codes/TennisBot/TennisWebSim` for
the built TennisWeb board embed. Override with:

```bash
TENNISWEB_SIM_ROOT=/path/to/TennisWebSim
```

## Migrated Sources

- `board/backend`
- `board/frontend`
- `board/static`
- `board/scripts`
- `board/deploy`
- `board/hardware`
- `scripts/data/record_stereo_video.py`
- `scripts/hardware/test_camera_ffmpeg.py`
- `scripts/hardware/test_camera_views.py`
- `src/boardweb`
- `tests/test_board_web_preview.py`

## Artifact Contract

Board deployment packages should include:

- backend Python source
- built `board/static`
- systemd units
- deployment scripts
- `manifest.json` with source commit, build commands, and verification output
