#!/usr/bin/env python3
"""Batch evaluation of homography-based landing prediction across multiple camera angles.

Generates synthetic tennis videos from various camera positions, auto-calibrates,
runs the pipeline, and compares predicted landing vs ground truth.

Usage:
    python scripts/batch_eval_cameras.py
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SRC_ROOT))
sys.path.insert(0, str(SCRIPTS_DIR))

from tennisbotcv_minimal.pipeline import run_pipeline as run_pipeline_minimal
from generate_synthetic_video import (
    BallConfig,
    CameraConfig,
    CameraProjection,
    COURT_LENGTH,
    COURT_WIDTH,
    NET_Y,
    generate_synthetic_video,
    generate_trajectory,
)


def _build_config_dict(video_path: str, pixel_corners: list, world_corners: list, fps: float, width: int, height: int, gravity: float, y_ground: float) -> dict:
    return {
        "experiment_name": "batch_eval",
        "input": {"mode": "video_file", "path": video_path, "fps": fps},
        "output": {"root_dir": "logs/runs"},
        "pipeline": {
            "detector": {
                "type": "color_threshold",
                "confidence_threshold": 0.2,
                "ball_rgb_threshold": {"red_min": 220, "green_min": 180, "blue_max": 120},
            },
            "tracker": {"max_match_distance_px": 50},
            "estimator": {"type": "kalman", "process_noise": 1.0, "measurement_noise": 0.5},
            "predictor": {
                "type": "projectile",
                "horizon_frames": 5,
                "gravity": gravity,
                "y_ground": y_ground,
            },
        },
        "render": {
            "width": width,
            "height": height,
            "save_debug_frames": False,
            "save_debug_video": False,
        },
        "court": {
            "enabled": True,
            "pixel_points": [[round(p[0], 1), round(p[1], 1)] for p in pixel_corners],
            "world_points": [[round(w[0], 1), round(w[1], 1)] for w in world_corners],
        },
    }


def _parse_prediction_from_metrics(metrics_path: Path) -> tuple[float | None, float | None, float | None]:
    """Extract last-frame landing prediction from metrics CSV."""
    last_landing_x: float | None = None
    last_landing_y: float | None = None
    last_time_to_landing: float | None = None
    with metrics_path.open() as f:
        for row in csv.DictReader(f):
            if row.get("pred_landing_x") and row.get("pred_landing_y"):
                last_landing_x = float(row["pred_landing_x"])
                last_landing_y = float(row["pred_landing_y"])
            if row.get("pred_time_to_landing"):
                last_time_to_landing = float(row["pred_time_to_landing"])
    return last_landing_x, last_landing_y, last_time_to_landing


def main() -> int:
    resolution = (640, 480)
    fps = 30.0
    fov = 50.0
    width, height = resolution
    lookat = (COURT_WIDTH / 2, NET_Y, 1.0)

    ball_cfg = BallConfig(
        start=(COURT_WIDTH / 2, 18.0, 1.5),
        velocity=(0.0, -5.0, 4.0),
        gravity=9.81,
    )
    _, _, gt_landing = generate_trajectory(ball_cfg, fps)
    if gt_landing is None:
        print("ERROR: ball does not land")
        return 1
    gt_landing_x, gt_landing_y, _ = gt_landing

    gravity_cfg = -9.81
    y_ground_cfg = 0.0

    world_corners = [(0.0, 0.0), (COURT_WIDTH, 0.0), (COURT_WIDTH, COURT_LENGTH), (0.0, COURT_LENGTH)]

    camera_configs = [
        ("mid_low",         (COURT_WIDTH / 2, -8, 2)),
        ("mid_high",        (COURT_WIDTH / 2, -8, 5)),
        ("far_low",         (COURT_WIDTH / 2, -14, 2)),
        ("far_high",        (COURT_WIDTH / 2, -14, 5)),
        ("offset_left",     (COURT_WIDTH / 2 - 3, -8, 3)),
        ("high_overhead",   (COURT_WIDTH / 2, -10, 12)),
        ("fov_wide60",      (COURT_WIDTH / 2, -8, 4)),
    ]
    results: list[dict] = []

    with TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        for label, cam_pos in camera_configs:
            fov_deg = 60 if "fov60" in label else fov
            cam_cfg = CameraConfig(pos=cam_pos, lookat=lookat, fov_deg=fov_deg, width=width, height=height)

            video_path = tmp / f"synthetic_{label}.mp4"
            gt = generate_synthetic_video(video_path, cam_cfg, ball_cfg, fps)

            cam_proj = CameraProjection(cam_cfg)
            pixel_corners = []
            for wx, wy in world_corners:
                pt = cam_proj.project((wx, wy, 0.0))
                if pt:
                    pixel_corners.append((pt[0], pt[1]))
                else:
                    pixel_corners.append((-1.0, -1.0))

            if any(p[0] < 0 for p in pixel_corners):
                print(f"  [{label}] SKIP — court not fully visible")
                continue

            config = _build_config_dict(
                str(video_path),
                pixel_corners, world_corners, fps,
                width, height, gravity_cfg, y_ground_cfg,
            )

            run_dir = run_pipeline_minimal(config, REPO_ROOT)
            pred_x, pred_y, pred_t = _parse_prediction_from_metrics(run_dir / "metrics.csv")

            err_x = abs(pred_x - gt_landing_x) if pred_x is not None else None
            err_y = abs(pred_y - gt_landing_y) if pred_y is not None else None
            err_t = abs(pred_t - gt["landing_time_s"]) if pred_t is not None else None

            results.append({
                "label": label,
                "cam_pos": list(cam_pos),
                "pred_landing_x": pred_x,
                "pred_landing_y": pred_y,
                "pred_time_s": pred_t,
                "err_x_m": round(err_x, 3) if err_x is not None else None,
                "err_y_m": round(err_y, 3) if err_y is not None else None,
                "err_t_s": round(err_t, 3) if err_t is not None else None,
            })

    print(f"\nGround truth landing: x={gt_landing_x:.3f}m  y={gt_landing_y:.3f}m  t={gt['landing_time_s']:.3f}s")
    print(f"Predictor config:   gravity={gravity_cfg}  y_ground={y_ground_cfg}")
    print()
    header = f"{'Config':<18s} {'cam_pos':<24s} {'pred_x':>8s} {'pred_y':>8s} {'pred_t':>8s}  {'err_x(m)':>9s} {'err_y(m)':>9s} {'err_t(s)':>9s}"
    print(header)
    print("-" * len(header))
    for r in results:
        pos_str = f"({r['cam_pos'][0]:.1f},{r['cam_pos'][1]:.0f},{r['cam_pos'][2]:.0f})"
        px = f"{r['pred_landing_x']:.3f}" if r['pred_landing_x'] is not None else ""
        py = f"{r['pred_landing_y']:.3f}" if r['pred_landing_y'] is not None else ""
        pt = f"{r['pred_time_s']:.3f}" if r['pred_time_s'] is not None else ""
        ex = f"{r['err_x_m']:.3f}" if r['err_x_m'] is not None else ""
        ey = f"{r['err_y_m']:.3f}" if r['err_y_m'] is not None else ""
        et = f"{r['err_t_s']:.3f}" if r['err_t_s'] is not None else ""
        print(
            f"{r['label']:<18s} {pos_str:<24s} "
            f"{px:>8s} {py:>8s} {pt:>8s}  "
            f"{ex:>9s} {ey:>9s} {et:>9s}"
        )

    if results:
        avg_err_y = np.mean([r["err_y_m"] for r in results if r["err_y_m"] is not None])
        print(f"\nAverage y-error: {avg_err_y:.3f}m across {len(results)} camera configs")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
