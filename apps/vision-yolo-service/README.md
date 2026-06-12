# Tennis Vision YOLO Service

Backend detection stream service for TennisWeb.

## Run

```bash
uv sync
uv run tennis-vision-yolo --host 0.0.0.0 --port 8765
```

Health and status:

```bash
curl http://localhost:8765/health
curl http://localhost:8765/vision/status
```

Start the fixture stream:

```bash
curl -X POST http://localhost:8765/vision/start
```

WebSocket stream:

```text
ws://localhost:8765/vision/stream
```

`ws://localhost:8765/vision` is also accepted for the current TennisWeb default.

## Current Runtime

The first runtime is `fixture`: it emits deterministic stereo detection frames
that match the frontend contract. The API shape is ready for a real YOLO
runtime to replace fixture frame generation.
