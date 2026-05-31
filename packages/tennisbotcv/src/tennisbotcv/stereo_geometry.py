from __future__ import annotations

import numpy as np


def epipolar_error_rectified(left_xy: tuple[float, float], right_xy: tuple[float, float]) -> float:
    return abs(float(left_xy[1]) - float(right_xy[1]))


def disparity_px(left_xy: tuple[float, float], right_xy: tuple[float, float]) -> float:
    return float(left_xy[0]) - float(right_xy[0])


def triangulate_rectified_point(
    projection_left: np.ndarray,
    projection_right: np.ndarray,
    left_xy: tuple[float, float],
    right_xy: tuple[float, float],
) -> np.ndarray:
    left_points = np.array(left_xy, dtype=np.float64).reshape(2, 1)
    right_points = np.array(right_xy, dtype=np.float64).reshape(2, 1)
    point_h = np.asarray(cv2_triangulate(projection_left, projection_right, left_points, right_points)).reshape(4)
    if abs(point_h[3]) < 1e-9:
        raise ValueError("Triangulation returned invalid homogeneous coordinate.")
    return point_h[:3] / point_h[3]


def cv2_triangulate(
    projection_left: np.ndarray,
    projection_right: np.ndarray,
    left_points: np.ndarray,
    right_points: np.ndarray,
) -> np.ndarray:
    import cv2

    return cv2.triangulatePoints(projection_left, projection_right, left_points, right_points)


def reproject_point(projection: np.ndarray, point_3d: np.ndarray) -> tuple[float, float]:
    point_h = np.append(point_3d.astype(np.float64), 1.0)
    projected = projection @ point_h.reshape(4, 1)
    if abs(projected[2, 0]) < 1e-9:
        raise ValueError("Point projects behind camera.")
    return (
        float(projected[0, 0] / projected[2, 0]),
        float(projected[1, 0] / projected[2, 0]),
    )


def reprojection_error_px(
    projection_left: np.ndarray,
    projection_right: np.ndarray,
    point_3d: np.ndarray,
    left_xy: tuple[float, float],
    right_xy: tuple[float, float],
) -> float:
    left_reproj = reproject_point(projection_left, point_3d)
    right_reproj = reproject_point(projection_right, point_3d)
    left_error = np.hypot(left_reproj[0] - left_xy[0], left_reproj[1] - left_xy[1])
    right_error = np.hypot(right_reproj[0] - right_xy[0], right_reproj[1] - right_xy[1])
    return float((left_error + right_error) / 2.0)
