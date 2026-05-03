#!/usr/bin/env python3
"""Generate synthetic tennis ball videos with 3D physics and pinhole camera projection.

Outputs an MP4 video + ground_truth.json for downstream calibration and pipeline evaluation.

Usage:
    python scripts/generate_synthetic_video.py --output data/samples/syn.mp4
    python scripts/generate_synthetic_video.py --cam-y -10 --fov 60 --output data/samples/syn_wide.mp4
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

COURT_WIDTH = 8.23
COURT_LENGTH = 23.77
NET_Y = 11.885
NET_HEIGHT = 0.914

COLOR_COURT = (60, 140, 70)
COLOR_LINES = (255, 255, 255)
COLOR_BALL = (50, 230, 230)
COLOR_BALL_OUTLINE = (0, 0, 0)
COLOR_NET = (180, 180, 180)
COLOR_SKY = (180, 200, 220)
COLOR_SHADOW = (30, 80, 40)
COLOR_TRAIL = (80, 200, 255)

BALL_RADIUS_PX = 6
TRAIL_LENGTH = 15


@dataclass
class CameraConfig:
    pos: tuple[float, float, float]
    lookat: tuple[float, float, float]
    fov_deg: float
    width: int
    height: int


@dataclass
class BallConfig:
    start: tuple[float, float, float]
    velocity: tuple[float, float, float]
    gravity: float = 9.81


class CameraProjection:
    def __init__(self, cfg: CameraConfig) -> None:
        pos = np.array(cfg.pos, dtype=np.float64)
        lookat = np.array(cfg.lookat, dtype=np.float64)

        z_axis = lookat - pos
        z_axis = z_axis / (np.linalg.norm(z_axis) + 1e-12)
        world_up = np.array([0.0, 0.0, 1.0])
        x_axis = np.cross(z_axis, world_up)
        x_axis = x_axis / (np.linalg.norm(x_axis) + 1e-12)
        y_axis = np.cross(z_axis, x_axis)

        self.R: np.ndarray = np.vstack([x_axis, y_axis, z_axis])
        self.t: np.ndarray = pos
        self.fy = cfg.height / (2.0 * np.tan(np.radians(cfg.fov_deg) / 2.0))
        self.fx = self.fy
        self.cx = cfg.width / 2.0
        self.cy = cfg.height / 2.0
        self.width = cfg.width
        self.height = cfg.height
        self._cfg = cfg

    def project(self, p_3d: tuple[float, float, float] | np.ndarray) -> tuple[float, float] | None:
        if isinstance(p_3d, tuple):
            p_3d = np.array(p_3d, dtype=np.float64)
        p_cam = self.R @ (p_3d.reshape(3) - self.t)
        if p_cam[2] <= 0:
            return None
        u = self.fx * p_cam[0] / p_cam[2] + self.cx
        v = self.fy * p_cam[1] / p_cam[2] + self.cy
        return (float(u), float(v))


def generate_trajectory(cfg: BallConfig, fps: float, max_duration: float = 10.0):
    x0, y0, z0 = cfg.start
    vx, vy, vz = cfg.velocity
    g = cfg.gravity

    if abs(g) < 1e-9:
        t_land = max_duration if abs(vz) < 1e-9 else max(0.0, -z0 / vz)
    else:
        disc = vz * vz + 2.0 * g * z0
        t_land = (vz + np.sqrt(max(0.0, disc))) / g

    t_land = min(t_land, max_duration)
    num_frames = max(3, int(t_land * fps) + 2)

    traj: list[tuple[float, float, float, float]] = []
    for i in range(num_frames):
        t = i / fps
        if t > t_land + 1e-6:
            break
        x = x0 + vx * t
        y = y0 + vy * t
        z = max(0.0, z0 + vz * t - 0.5 * g * t * t)
        traj.append((t, x, y, z))
        if z <= 0 and t > 0.01:
            break

    landing_3d: tuple[float, float, float] | None = None
    if t_land < max_duration:
        lx = x0 + vx * t_land
        ly = y0 + vy * t_land
        landing_3d = (lx, ly, 0.0)
        if len(traj) > 0 and traj[-1][0] < t_land - 1e-6:
            traj.append((t_land, lx, ly, 0.0))

    return traj, t_land, landing_3d


def render_frame(cam: CameraProjection, ball_3d: tuple[float, float, float], traj_history: list[tuple[float, float, float]]) -> np.ndarray:
    img = np.full((cam.height, cam.width, 3), COLOR_SKY, dtype=np.uint8)

    # Court surface
    corners_3d = np.array([
        [0, 0, 0], [COURT_WIDTH, 0, 0],
        [COURT_WIDTH, COURT_LENGTH, 0], [0, COURT_LENGTH, 0],
    ], dtype=np.float64)
    corner_pts = []
    for c in corners_3d:
        pt = cam.project(c)
        if pt is not None:
            corner_pts.append(pt)
    if len(corner_pts) >= 4:
        pts_arr = np.array(corner_pts, dtype=np.int32)
        cv2.fillPoly(img, [pts_arr], COLOR_COURT)

    # Court lines
    segments = [
        ((0, 0, 0), (COURT_WIDTH, 0, 0)),
        ((0, COURT_LENGTH, 0), (COURT_WIDTH, COURT_LENGTH, 0)),
        ((0, 0, 0), (0, COURT_LENGTH, 0)),
        ((COURT_WIDTH, 0, 0), (COURT_WIDTH, COURT_LENGTH, 0)),
        ((0, NET_Y - 6.40, 0), (COURT_WIDTH, NET_Y - 6.40, 0)),
        ((0, NET_Y + 6.40, 0), (COURT_WIDTH, NET_Y + 6.40, 0)),
        ((COURT_WIDTH / 2, NET_Y - 6.40, 0), (COURT_WIDTH / 2, NET_Y + 6.40, 0)),
        ((COURT_WIDTH / 2, -0.15, 0), (COURT_WIDTH / 2, 0.15, 0)),
        ((COURT_WIDTH / 2, COURT_LENGTH - 0.15, 0), (COURT_WIDTH / 2, COURT_LENGTH + 0.15, 0)),
    ]
    for p1, p2 in segments:
        a = cam.project(p1)
        b = cam.project(p2)
        if a and b:
            cv2.line(img, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), COLOR_LINES, 2)

    # Net
    for base_x_factor in (0.0, 1.0):
        base = np.array([COURT_WIDTH * base_x_factor, NET_Y, 0.0])
        top = np.array([COURT_WIDTH * base_x_factor, NET_Y, NET_HEIGHT])
        p_base = cam.project(base)
        p_top = cam.project(top)
        if p_base and p_top:
            cv2.line(img, (int(p_base[0]), int(p_base[1])), (int(p_top[0]), int(p_top[1])), COLOR_NET, 3)
    ptl = cam.project((0.0, NET_Y, NET_HEIGHT))
    ptr = cam.project((COURT_WIDTH, NET_Y, NET_HEIGHT))
    if ptl and ptr:
        cv2.line(img, (int(ptl[0]), int(ptl[1])), (int(ptr[0]), int(ptr[1])), COLOR_NET, 2)

    # Trail history
    trail_pts: list[tuple[int, int]] = []
    for hist in traj_history[-TRAIL_LENGTH:]:
        pt = cam.project(hist)
        if pt:
            trail_pts.append((int(pt[0]), int(pt[1])))
    for i in range(1, len(trail_pts)):
        alpha = int(255 * i / len(trail_pts))
        cv2.line(img, trail_pts[i - 1], trail_pts[i], (alpha, 180, 255 - alpha // 2), 1)

    # Ball shadow
    sh_pt = cam.project((ball_3d[0], ball_3d[1], 0.02))
    if sh_pt:
        sr = max(2, int(BALL_RADIUS_PX * 0.7))
        cv2.circle(img, (int(sh_pt[0]), int(sh_pt[1])), sr, COLOR_SHADOW, -1)

    # Ball
    b_pt = cam.project(ball_3d)
    if b_pt:
        bx, by = int(b_pt[0]), int(b_pt[1])
        cv2.circle(img, (bx, by), BALL_RADIUS_PX, COLOR_BALL, -1)
        cv2.circle(img, (bx, by), BALL_RADIUS_PX, COLOR_BALL_OUTLINE, 1)

    return img


def generate_synthetic_video(output_path: Path, cam_cfg: CameraConfig, ball_cfg: BallConfig, fps: float = 30.0, lookat_velocity: tuple[float, float, float] | None = None) -> dict:
    traj, t_land, landing_3d = generate_trajectory(ball_cfg, fps)

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(output_path), fourcc, fps, (cam_cfg.width, cam_cfg.height))

    # First camera used for GT corners
    cam_first = CameraProjection(cam_cfg)

    traj_history: list[tuple[float, float, float]] = []
    current_lookat = list(cam_cfg.lookat)
    for frame_idx, (_, bx, by, bz) in enumerate(traj):
        if lookat_velocity is not None:
            dt = frame_idx / fps
            current_lookat = [
                cam_cfg.lookat[0] + lookat_velocity[0] * dt,
                cam_cfg.lookat[1] + lookat_velocity[1] * dt,
                cam_cfg.lookat[2] + lookat_velocity[2] * dt,
            ]
            cam = CameraProjection(CameraConfig(
                pos=cam_cfg.pos, lookat=tuple(current_lookat),
                fov_deg=cam_cfg.fov_deg, width=cam_cfg.width, height=cam_cfg.height,
            ))
        else:
            cam = cam_first

        ball = (bx, by, bz)
        traj_history.append(ball)
        frame = render_frame(cam, ball, traj_history)
        cv2.putText(frame, f"t={traj_history[-1][0] if hasattr(traj_history[-1], '__getitem__') else ''}", (8, 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        writer.write(frame)

    writer.release()

    # Auto-calibration points: court corners (pixel, world)
    world_corners = [
        (0.0, 0.0), (COURT_WIDTH, 0.0),
        (COURT_WIDTH, COURT_LENGTH), (0.0, COURT_LENGTH),
    ]
    pixel_corners = []
    for wx, wy in world_corners:
        pt = cam_first.project((wx, wy, 0.0))
        if pt:
            pixel_corners.append([round(pt[0], 1), round(pt[1], 1)])
        else:
            pixel_corners.append(None)

    gt = {
        "ball_start": list(ball_cfg.start),
        "ball_velocity": list(ball_cfg.velocity),
        "gravity": ball_cfg.gravity,
        "landing_time_s": round(t_land, 4),
        "landing_3d": [round(v, 4) for v in landing_3d] if landing_3d else None,
        "camera_position": list(cam_cfg.pos),
        "camera_lookat": list(cam_cfg.lookat),
        "camera_fov_deg": cam_cfg.fov_deg,
        "resolution": [cam_cfg.width, cam_cfg.height],
        "fps": fps,
        "court_corners_pixel": pixel_corners,
        "court_corners_world": [list(w) for w in world_corners],
        "trajectory_3d": [[round(t, 4), round(x, 4), round(y, 4), round(z, 4)] for t, x, y, z in traj],
    }
    return gt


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
    parser.add_argument("--gt", default=None, help="Ground truth JSON path (default: <output>.json)")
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

    out_video = Path(args.output)
    out_video.parent.mkdir(parents=True, exist_ok=True)
    gt = generate_synthetic_video(out_video, cam_cfg, ball_cfg, args.fps)

    gt_path = Path(args.gt) if args.gt else out_video.with_suffix(".gt.json")
    gt_path.write_text(json.dumps(gt, indent=2), encoding="utf-8")

    print(f"Video: {out_video} ({len(gt['trajectory_3d'])} frames)")
    print(f"Ground truth: {gt_path}")
    if gt["landing_3d"]:
        print(f"Landing (3D): ({gt['landing_3d'][0]:.3f}, {gt['landing_3d'][1]:.3f}) at t={gt['landing_time_s']:.3f}s")
    print(f"Calibration corners (pixel→world):")
    for pw, ww in zip(gt["court_corners_pixel"], gt["court_corners_world"]):
        print(f"  {pw} → {ww}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
