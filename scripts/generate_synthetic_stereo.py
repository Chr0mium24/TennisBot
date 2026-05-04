#!/usr/bin/env python3

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys

import cv2
import numpy as np


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"

if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from tennisbotcv_minimal.stereo_calib import create_stereo_calibration


_MODULE_PATH = REPO_ROOT / "scripts" / "generate_synthetic_video.py"
_SPEC = importlib.util.spec_from_file_location("generate_synthetic_video_module", _MODULE_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError(f"Cannot load synthetic video module from {_MODULE_PATH}")
_MODULE = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MODULE
_SPEC.loader.exec_module(_MODULE)

BallConfig = _MODULE.BallConfig
CameraConfig = _MODULE.CameraConfig
CameraProjection = _MODULE.CameraProjection
generate_synthetic_video = _MODULE.generate_synthetic_video


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic stereo tennis videos")
    parser.add_argument("--output-dir", default="data/samples/stereo_synthetic")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--fov", type=float, default=50.0)
    parser.add_argument("--baseline", type=float, default=0.10)
    parser.add_argument("--cam-x", type=float, default=4.115)
    parser.add_argument("--cam-y", type=float, default=-8.0)
    parser.add_argument("--cam-z", type=float, default=4.0)
    parser.add_argument("--look-x", type=float, default=4.115)
    parser.add_argument("--look-y", type=float, default=11.885)
    parser.add_argument("--look-z", type=float, default=1.0)
    parser.add_argument("--ball-x", type=float, default=4.115)
    parser.add_argument("--ball-y", type=float, default=18.0)
    parser.add_argument("--ball-z", type=float, default=1.5)
    parser.add_argument("--vel-x", type=float, default=0.3)
    parser.add_argument("--vel-y", type=float, default=-6.0)
    parser.add_argument("--vel-z", type=float, default=4.5)
    parser.add_argument("--gravity", type=float, default=9.81)
    args = parser.parse_args()

    output_dir = REPO_ROOT / args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    left_video = output_dir / "left.mp4"
    right_video = output_dir / "right.mp4"

    half_baseline = args.baseline / 2.0
    left_cfg = CameraConfig(
        pos=(args.cam_x - half_baseline, args.cam_y, args.cam_z),
        lookat=(args.look_x - half_baseline, args.look_y, args.look_z),
        fov_deg=args.fov,
        width=args.width,
        height=args.height,
    )
    right_cfg = CameraConfig(
        pos=(args.cam_x + half_baseline, args.cam_y, args.cam_z),
        lookat=(args.look_x + half_baseline, args.look_y, args.look_z),
        fov_deg=args.fov,
        width=args.width,
        height=args.height,
    )
    ball_cfg = BallConfig(
        start=(args.ball_x, args.ball_y, args.ball_z),
        velocity=(args.vel_x, args.vel_y, args.vel_z),
        gravity=args.gravity,
    )

    left_gt = generate_synthetic_video(left_video, left_cfg, ball_cfg, args.fps)
    right_gt = generate_synthetic_video(right_video, right_cfg, ball_cfg, args.fps)

    left_proj = CameraProjection(left_cfg)
    right_proj = CameraProjection(right_cfg)
    camera_matrix_left = _camera_matrix_from_projection(left_proj)
    camera_matrix_right = _camera_matrix_from_projection(right_proj)
    rotation_left = left_proj.R
    rotation_right = right_proj.R
    translation_left = (-rotation_left @ _as_col(left_cfg.pos)).reshape(3)
    translation_right = (-rotation_right @ _as_col(right_cfg.pos)).reshape(3)
    rotation = rotation_right @ rotation_left.T
    translation = translation_right - rotation @ translation_left

    essential = _skew(translation) @ rotation
    fundamental = np.linalg.inv(camera_matrix_right).T @ essential @ np.linalg.inv(camera_matrix_left)

    calibration = create_stereo_calibration(
        image_size=(args.width, args.height),
        camera_matrix_left=camera_matrix_left,
        dist_coeffs_left=np.zeros((5, 1), dtype=float),
        camera_matrix_right=camera_matrix_right,
        dist_coeffs_right=np.zeros((5, 1), dtype=float),
        rotation=rotation,
        translation=translation.reshape(3, 1),
        essential=essential,
        fundamental=fundamental,
    )
    calibration_path = output_dir / "stereo_calibration.json"
    calibration.save(calibration_path)

    payload = {
        "left_gt": left_gt,
        "right_gt": right_gt,
        "baseline_m": args.baseline,
        "calibration_path": str(calibration_path.relative_to(REPO_ROOT)),
    }
    (output_dir / "stereo_gt.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Left video: {left_video}")
    print(f"Right video: {right_video}")
    print(f"Calibration: {calibration_path}")
    print(f"Ground truth: {output_dir / 'stereo_gt.json'}")
    return 0


def _camera_matrix_from_projection(projection: CameraProjection):
    import numpy as np

    return np.array(
        [
            [projection.fx, 0.0, projection.cx],
            [0.0, projection.fy, projection.cy],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


def _as_col(values: tuple[float, float, float]):
    import numpy as np

    return np.array(values, dtype=np.float64).reshape(3, 1)


def _skew(translation):
    import numpy as np

    tx, ty, tz = translation.reshape(3)
    return np.array([[0.0, -tz, ty], [tz, 0.0, -tx], [-ty, tx, 0.0]], dtype=np.float64)


if __name__ == "__main__":
    raise SystemExit(main())
