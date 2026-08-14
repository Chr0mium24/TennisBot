# Headless YOLO experiment

Date: 2026-06-15

## Goal

Add a command-line experiment path that runs without opening a visible browser,
feeds generated camera frames through the existing backend YOLO service, and
exports repeatable experiment artifacts.

## Command

```bash
bun run experiment:headless --config experiments/headless-yolo.example.json
```

The command can start `apps/vision-yolo-service` automatically or connect to an
already-running service with `--no-start-yolo`.

## Outputs

Each run writes:

- `manifest.json`
- `config.json`
- `detections.json`
- `truth_frames.json`
- `summary.md`

## Current Scope

This first headless path uses deterministic synthetic camera frames generated in
the CLI so it does not need a visible browser window. It exercises the same
`/vision/config`, `/vision/start`, `/vision/frame`, and `/vision/stop` backend
YOLO API used by the browser app.

Future work can swap the synthetic frame source for Playwright/Three.js canvas
captures while preserving the same config and output contract.

## Result

Completed.

Verification:

```bash
bun run experiment:headless --config experiments/headless-yolo.example.json --output runs/headless-yolo-smoke
bun run typecheck
cd apps/vision-yolo-service && uv run --with pytest python -m pytest
```

Smoke output:

```text
frames=48 detections=0 avg_latency_ms=0.001
```

The smoke run used no `TENNIS_YOLO_MODEL`, so zero detections are expected. With
`--model /path/to/best.pt` or `TENNIS_YOLO_MODEL=/path/to/best.pt`, the same
command loads Ultralytics YOLO through the backend service and exports actual
detections.
