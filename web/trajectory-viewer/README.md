# Trajectory Viewer

The workstation trajectory viewer now lives in the Bun/TypeScript workbench:

```sh
bun run dev:web
```

Open `http://127.0.0.1:5174/trajectory-viewer`. The page lists local
`cam1`/`cam2` videos from `data/raw/stereo_sessions`, model weights from
`yolo/models` and `yolo/runs/training`, and calibration JSON files from
`data/calibration`.

The backend task is:

```sh
uv run python scripts/eval/run_stereo_video_trajectory_report.py --help
```

It runs YOLO on both videos, triangulates matching detections, fits a
fixed-magnitude gravity model with `g=9.81`, predicts the trajectory and bounce
point when enough points exist, then writes `report.json` and CSV outputs under
`runs/trajectory_reports/`.

If stereo frames look visually correct but epipolar/reprojection errors are
large, use `--right-frame-offset N` or `--auto-frame-offset-search-radius N` on
the backend task to compensate for frame-level left/right video sync drift.

The older standalone HTML generator is still available for already-produced
CSV files:

```sh
uv run python scripts/eval/generate_trajectory_html.py --help
```
