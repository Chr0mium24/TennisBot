#!/usr/bin/env python3
"""Generate a synthetic tennis ball video with 3D physics and pinhole camera.

Outputs MP4 + ground_truth.json for pipeline testing.

Usage:
    python scripts/data/generate_synthetic_video.py --output data/samples/syn.mp4
    python scripts/data/generate_synthetic_video.py --cam-y -10 --fov 60 --output data/samples/syn_wide.mp4
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from tennisbotcv_minimal.synthetic import (
    COURT_WIDTH,
    NET_Y,
    BallConfig,
    CameraConfig,
    generate_synthetic_video,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic tennis ball video")
    parser.add_argument("--output", default="data/samples/synthetic.mp4")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--fov", type=float, default=50.0)
    parser.add_argument("--cam-x", type=float, default=COURT_WIDTH / 2)
    parser.add_argument("--cam-y", type=float, default=-8.0)
    parser.add_argument("--cam-z", type=float, default=4.0)
    parser.add_argument("--look-x", type=float, default=COURT_WIDTH / 2)
    parser.add_argument("--look-y", type=float, default=11.885)
    parser.add_argument("--look-z", type=float, default=1.0)
    parser.add_argument("--ball-x", type=float, default=COURT_WIDTH / 2)
    parser.add_argument("--ball-y", type=float, default=18.0)
    parser.add_argument("--ball-z", type=float, default=1.5)
    parser.add_argument("--vel-x", type=float, default=0.0)
    parser.add_argument("--vel-y", type=float, default=-5.0)
    parser.add_argument("--vel-z", type=float, default=4.0)
    parser.add_argument("--gravity", type=float, default=9.81)
    parser.add_argument("--gt", default=None, help="Ground truth JSON path (default: <output>.gt.json)")
    args = parser.parse_args()

    cam_cfg = CameraConfig(
        pos=(args.cam_x, args.cam_y, args.cam_z),
        lookat=(args.look_x, args.look_y, args.look_z),
        fov_deg=args.fov,
        width=args.width,
        height=args.height,
    )
    ball_cfg = BallConfig(
        start=(args.ball_x, args.ball_y, args.ball_z),
        velocity=(args.vel_x, args.vel_y, args.vel_z),
        gravity=args.gravity,
    )

    out_video = REPO_ROOT / args.output
    out_video.parent.mkdir(parents=True, exist_ok=True)
    gt = generate_synthetic_video(out_video, cam_cfg, ball_cfg, args.fps)

    gt_path = REPO_ROOT / (args.gt if args.gt else args.output.replace(".mp4", ".gt.json"))
    gt_path.write_text(json.dumps(gt, indent=2), encoding="utf-8")

    print(f"Video: {out_video} ({len(gt['trajectory_3d'])} frames)")
    print(f"Ground truth: {gt_path}")
    if gt["landing_3d"]:
        print(f"Landing (3D): ({gt['landing_3d'][0]:.3f}, {gt['landing_3d'][1]:.3f}) at t={gt['landing_time_s']:.3f}s")
    print("Calibration corners (pixel -> world):")
    for pw, ww in zip(gt["court_corners_pixel"], gt["court_corners_world"]):
        print(f"  {pw} -> {ww}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
