#!/usr/bin/env python3
"""Shared stereo geometry helpers for evaluation scripts."""

from __future__ import annotations

import json
import math
from pathlib import Path

import cv2
import numpy as np


def load_calibration(path: Path) -> dict[str, np.ndarray]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        "K1": np.asarray(payload["camera_matrix_left"], dtype=np.float64),
        "d1": np.asarray(payload["dist_coeffs_left"], dtype=np.float64),
        "K2": np.asarray(payload["camera_matrix_right"], dtype=np.float64),
        "d2": np.asarray(payload["dist_coeffs_right"], dtype=np.float64),
        "R": np.asarray(payload["rotation"], dtype=np.float64),
        "t": np.asarray(payload["translation"], dtype=np.float64).reshape(3, 1),
        "F": np.asarray(payload["fundamental"], dtype=np.float64),
    }


def symmetric_epipolar_error(
    F: np.ndarray,
    left_xy: tuple[float, float],
    right_xy: tuple[float, float],
) -> float:
    left_h = np.array([left_xy[0], left_xy[1], 1.0], dtype=np.float64)
    right_h = np.array([right_xy[0], right_xy[1], 1.0], dtype=np.float64)
    line_right = F @ left_h
    line_left = F.T @ right_h
    dist_right = abs(float(line_right @ right_h)) / max(
        math.hypot(line_right[0], line_right[1]),
        1e-9,
    )
    dist_left = abs(float(line_left @ left_h)) / max(
        math.hypot(line_left[0], line_left[1]),
        1e-9,
    )
    return 0.5 * (dist_left + dist_right)


def triangulate_raw(
    calib: dict[str, np.ndarray],
    left_xy: tuple[float, float],
    right_xy: tuple[float, float],
) -> np.ndarray | None:
    left = cv2.undistortPoints(
        np.array([[left_xy]], dtype=np.float64),
        calib["K1"],
        calib["d1"],
    ).reshape(2, 1)
    right = cv2.undistortPoints(
        np.array([[right_xy]], dtype=np.float64),
        calib["K2"],
        calib["d2"],
    ).reshape(2, 1)
    p1 = np.hstack([np.eye(3), np.zeros((3, 1))])
    p2 = np.hstack([calib["R"], calib["t"]])
    point_h = cv2.triangulatePoints(p1, p2, left, right).reshape(4)
    if abs(float(point_h[3])) < 1e-9:
        return None
    return point_h[:3] / point_h[3]


def valid_depth(calib: dict[str, np.ndarray], point: np.ndarray) -> bool:
    if not np.all(np.isfinite(point)):
        return False
    left_z = float(point[2])
    right_z = float((calib["R"] @ point.reshape(3, 1) + calib["t"])[2, 0])
    return 0.2 <= left_z <= 80.0 and right_z > 0.2


def reprojection_error(
    calib: dict[str, np.ndarray],
    point: np.ndarray,
    left_xy: tuple[float, float],
    right_xy: tuple[float, float],
) -> float:
    left_proj, _ = cv2.projectPoints(
        point.reshape(1, 1, 3),
        np.zeros((3, 1), dtype=np.float64),
        np.zeros((3, 1), dtype=np.float64),
        calib["K1"],
        calib["d1"],
    )
    rvec, _ = cv2.Rodrigues(calib["R"])
    right_proj, _ = cv2.projectPoints(
        point.reshape(1, 1, 3),
        rvec,
        calib["t"],
        calib["K2"],
        calib["d2"],
    )
    lx, ly = left_proj.reshape(2)
    rx, ry = right_proj.reshape(2)
    left_error = math.hypot(float(lx) - left_xy[0], float(ly) - left_xy[1])
    right_error = math.hypot(float(rx) - right_xy[0], float(ry) - right_xy[1])
    return 0.5 * (left_error + right_error)
