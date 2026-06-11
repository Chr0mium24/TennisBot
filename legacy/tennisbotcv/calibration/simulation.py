from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class CameraProfile:
    name: str
    width: int
    height: int
    hfov_deg: float
    vfov_deg: float
    pixel_pitch_um: float
    dist_coeffs: tuple[float, float, float, float, float]


def make_camera_profile(name: str, width: int, height: int) -> CameraProfile:
    if name == "wide":
        return CameraProfile(
            name=name,
            width=width,
            height=height,
            hfov_deg=116.0,
            vfov_deg=61.0,
            pixel_pitch_um=1.45,
            dist_coeffs=(-0.22, 0.055, 0.0012, -0.0008, -0.008),
        )
    if name == "tele":
        return CameraProfile(
            name=name,
            width=width,
            height=height,
            hfov_deg=42.0,
            vfov_deg=24.0,
            pixel_pitch_um=1.45,
            dist_coeffs=(-0.045, 0.012, 0.00025, -0.0002, -0.0015),
        )
    raise ValueError(f"Unknown profile: {name}")


def camera_matrix_from_fov(profile: CameraProfile) -> np.ndarray:
    fx = profile.width / (2.0 * math.tan(math.radians(profile.hfov_deg) / 2.0))
    fy = profile.height / (2.0 * math.tan(math.radians(profile.vfov_deg) / 2.0))
    return np.asarray(
        [
            [fx, 0.0, (profile.width - 1.0) / 2.0],
            [0.0, fy, (profile.height - 1.0) / 2.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


def euler_to_rotation(pitch: float, yaw: float, roll: float) -> np.ndarray:
    cp = math.cos(pitch)
    sp = math.sin(pitch)
    cy = math.cos(yaw)
    sy = math.sin(yaw)
    cr = math.cos(roll)
    sr = math.sin(roll)
    rot_x = np.asarray([[1.0, 0.0, 0.0], [0.0, cp, -sp], [0.0, sp, cp]], dtype=np.float64)
    rot_y = np.asarray([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
    rot_z = np.asarray([[cr, -sr, 0.0], [sr, cr, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    return rot_z @ rot_y @ rot_x


def is_pose_usable(projected: np.ndarray, width: int, height: int) -> bool:
    points = projected.reshape(-1, 2)
    margin = 12
    return bool(
        np.all(points[:, 0] > margin)
        and np.all(points[:, 0] < width - margin)
        and np.all(points[:, 1] > margin)
        and np.all(points[:, 1] < height - margin)
    )


def count_inside(points: np.ndarray, width: int, height: int, margin: int) -> int:
    xy = points.reshape(-1, 2)
    mask = (
        (xy[:, 0] >= margin)
        & (xy[:, 0] < width - margin)
        & (xy[:, 1] >= margin)
        & (xy[:, 1] < height - margin)
    )
    return int(np.count_nonzero(mask))
