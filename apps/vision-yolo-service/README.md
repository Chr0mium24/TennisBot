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

Start frame processing:

```bash
curl -X POST http://localhost:8765/vision/start
```

WebSocket stream:

```text
ws://localhost:8765/vision/stream
```

`ws://localhost:8765/vision` is also accepted for the current TennisWeb default.

## Current Runtime

The service is frame-input driven. TennisWeb uploads the current displayed video
frame to `POST /vision/frame`; the service broadcasts the matching detection
frame on WebSocket.

Without a model, `/vision/frame` returns an empty detection list and a clear
status message. To run real YOLO inference, install the optional runtime and set
the model path before starting the service:

```bash
uv sync --extra yolo
TENNIS_YOLO_MODEL=/path/to/best.pt uv run tennis-vision-yolo --host 0.0.0.0 --port 8765
```
