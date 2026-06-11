# Board Web Architecture

Date: 2026-06-11

## Scope

The board web service owns runtime camera operations and board service control:

- camera preview;
- snapshot capture;
- stereo or single-camera recording;
- recording download, conversion, zip, and delete actions;
- systemd service status, actions, and logs;
- TennisWeb scene shell.

Calibration capture/solve and detector labeling/training are no longer part of board web.
The TennisWeb board embed should be produced by `TennisWebSim_seed` when that
external project is available; `board/frontend` only copies the built artifact
into `board/static/tennisweb`.
The board repository no longer owns the TennisWeb React/Three source tree.

## Backend

```text
board/backend/
  app.py          FastAPI routes
  config.py       camera, capture, recording, and service config
  models.py       response/request models
  pipeline.py     GStreamer/OpenCV preview, snapshot, and recording process control
  services.py     whitelisted systemd service control
  run_server.py   entrypoint
```

Runtime modes:

- `idle`
- `preview`
- `record`

The process manager keeps preview and recording ownership explicit so camera devices are not accidentally shared by competing pipelines.

## Pages

```text
/
/record
/tennisweb
/services
```

Static assets live in:

```text
board/static/
```

Frontend source lives in:

```text
board/frontend/
```

Build with:

```bash
cd board/frontend
bun run build
```

## Deployment

The systemd service starts:

```text
/userdata/python/bin/python3 /userdata/board_web/run_server.py
```

Required runtime directories:

```text
/userdata/recordings
/tmp/board_web_snapshots
```

Detector model packages and calibration packages should be produced by their standalone projects and consumed through narrow runtime adapters when those adapters are added.
