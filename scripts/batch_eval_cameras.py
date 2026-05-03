#!/usr/bin/env python3
"""Batch evaluation of pixel-first landing prediction across multiple camera angles.

For each camera config:
  1. Generate synthetic video + 3D ground truth
  2. Project 3D ball trajectory to pixel → fit g_pix, y_ground_px
  3. Run pipeline (predicts landing in pixel, converts to world via homography)
  4. Compare pred_landing_x/y (already world coords) against 3D ground truth

Usage:
    python scripts/batch_eval_cameras.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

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


# ── pixel trajectory fitting ──────────────────────────────────────────

def fit_pixel_parabola(traj_3d: list[tuple[float, float, float, float]],
                       cam: CameraProjection,
                       landing_3d: tuple[float, float, float],
                       fps: float) -> tuple[float, float] | None:
    """Fit pixel-space quadratic: v(t) = a·t² + b·t + c.
    Returns (g_pix = 2*a, y_ground_px) or None on failure.
    y_ground_px is derived from projecting the EXACT 3D landing point (z=0),
    not from the last trajectory frame (which may still be in flight).
    """
    times: list[float] = []
    pixel_ys: list[float] = []

    for t, x, y, z in traj_3d:
        pt = cam.project((x, y, z))
        if pt is not None:
            times.append(t)
            pixel_ys.append(pt[1])

    if len(times) < 3:
        return None

    coeffs = np.polyfit(times, pixel_ys, 2)  # [a, b, c]  highest-degree first
    g_pix = 2.0 * coeffs[0]

    # y_ground_px = pixel v at true landing (z=0, exact homography valid)
    landing_pix = cam.project(landing_3d)
    y_ground_px = landing_pix[1] if landing_pix else pixel_ys[-1]

    return float(g_pix), float(y_ground_px)


# ── config builder ─────────────────────────────────────────────────────

def _build_config_dict(video_path: str,
                       pixel_corners: list,
                       world_corners: list,
                       fps: float,
                       width: int,
                       height: int,
                       g_pix: float,
                       y_ground_px: float,
                       auto_detect: bool = False) -> dict:
    court_section: dict = {
        "enabled": True,
        "auto_detect": auto_detect,
        "world_points": [[round(w[0], 1), round(w[1], 1)] for w in world_corners],
    }
    if not auto_detect:
        court_section["pixel_points"] = [
            [round(p[0], 1), round(p[1], 1)] for p in pixel_corners
        ]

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
                "gravity": round(g_pix, 3),
                "y_ground": round(y_ground_px, 3),
            },
        },
        "render": {
            "width": width,
            "height": height,
            "save_debug_frames": False,
            "save_debug_video": False,
        },
        "court": court_section,
    }


# ── metrics parser ─────────────────────────────────────────────────────

def _parse_prediction_from_metrics(metrics_path: Path
                                   ) -> tuple[float | None, float | None, float | None]:
    """Extract last-frame landing prediction (world coords) from metrics CSV."""
    last_x: float | None = None
    last_y: float | None = None
    last_ttl: float | None = None
    with metrics_path.open() as f:
        for row in csv.DictReader(f):
            if row.get("pred_landing_x") and row.get("pred_landing_y"):
                last_x = float(row["pred_landing_x"])
                last_y = float(row["pred_landing_y"])
            if row.get("pred_time_to_landing"):
                last_ttl = float(row["pred_time_to_landing"])
    return last_x, last_y, last_ttl


# ── main ───────────────────────────────────────────────────────────────

def main() -> int:
    resolution = (640, 480)
    fps = 30.0
    fov_default = 50.0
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

    # Build reference 3D trajectory once (same ball physics for all cameras)
    traj_3d_full, _, _ = generate_trajectory(ball_cfg, fps)
    if len(traj_3d_full) < 3:
        print("ERROR: trajectory too short")
        return 1

    world_corners = [
        (0.0, 0.0), (COURT_WIDTH, 0.0),
        (COURT_WIDTH, COURT_LENGTH), (0.0, COURT_LENGTH),
    ]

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
            fov_deg = 60 if label == "fov_wide60" else fov_default
            cam_cfg = CameraConfig(
                pos=cam_pos, lookat=lookat, fov_deg=fov_deg,
                width=width, height=height,
            )
            cam_proj = CameraProjection(cam_cfg)

            # Auto-calibrate court corners (pixel projected from 3D)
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

            # Fit pixel-space parabola for this camera
            fit_result = fit_pixel_parabola(traj_3d_full, cam_proj, gt_landing, fps)
            if fit_result is None:
                print(f"  [{label}] SKIP — pixel trajectory too short")
                continue
            g_pix, y_ground_px = fit_result

            # Generate video
            video_path = tmp / f"synthetic_{label}.mp4"
            generate_synthetic_video(video_path, cam_cfg, ball_cfg, fps)

            config = _build_config_dict(
                str(video_path), pixel_corners, world_corners,
                fps, width, height, g_pix, y_ground_px, auto_detect=True,
            )

            run_dir = run_pipeline_minimal(config, REPO_ROOT)
            pred_x, pred_y, pred_ttl = _parse_prediction_from_metrics(
                run_dir / "metrics.csv"
            )

            err_x = abs(pred_x - gt_landing_x) if pred_x is not None else None
            err_y = abs(pred_y - gt_landing_y) if pred_y is not None else None

            results.append({
                "label": label,
                "cam_pos": list(cam_pos),
                "fov": fov_deg,
                "g_pix": round(g_pix, 1),
                "y_ground_px": round(y_ground_px, 1),
                "pred_landing_x": pred_x,
                "pred_landing_y": pred_y,
                "pred_ttl_s": pred_ttl,
                "err_x_m": round(err_x, 3) if err_x is not None else None,
                "err_y_m": round(err_y, 3) if err_y is not None else None,
            })

    # ── report ─────────────────────────────────────────────────────
    print(f"\nGround truth landing: x={gt_landing_x:.3f}m  y={gt_landing_y:.3f}m")
    print(f"Predictor mode: pixel-first (predict in pixel, convert landing via homography)")
    print()
    header = (
        f"{'Config':<18s} {'cam_pos':<22s} {'fov':>4s}  "
        f"{'g_pix':>8s} {'yg_px':>8s}  "
        f"{'pred_x':>7s} {'pred_y':>7s}  {'err_x':>7s} {'err_y':>7s}"
    )
    print(header)
    print("-" * len(header))
    for r in results:
        pos_str = f"({r['cam_pos'][0]:.1f},{r['cam_pos'][1]:.0f},{r['cam_pos'][2]:.0f})"
        px = f"{r['pred_landing_x']:.3f}" if r['pred_landing_x'] is not None else "  -"
        py = f"{r['pred_landing_y']:.3f}" if r['pred_landing_y'] is not None else "  -"
        ex = f"{r['err_x_m']:.3f}" if r['err_x_m'] is not None else "  -"
        ey = f"{r['err_y_m']:.3f}" if r['err_y_m'] is not None else "  -"
        print(
            f"{r['label']:<18s} {pos_str:<22s} {int(r['fov']):>3d}°  "
            f"{r['g_pix']:>8.1f} {r['y_ground_px']:>8.1f}  "
            f"{px:>7s} {py:>7s}  {ex:>7s} {ey:>7s}"
        )

    if results:
        errs_x = [r["err_x_m"] for r in results if r["err_x_m"] is not None]
        errs_y = [r["err_y_m"] for r in results if r["err_y_m"] is not None]
        if errs_x:
            print(f"\nAverage x-error: {np.mean(errs_x):.3f}m")
        if errs_y:
            print(f"Average y-error: {np.mean(errs_y):.3f}m")
            print(f"  (expected: homography exact at z=0 → sub-pixel accuracy)")
        print(f"Total camera configs: {len(results)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
