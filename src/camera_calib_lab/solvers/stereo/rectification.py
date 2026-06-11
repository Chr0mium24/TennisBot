from __future__ import annotations

import cv2
import numpy as np


def rectification_y_residuals(
    left_points: list[np.ndarray],
    right_points: list[np.ndarray],
    image_size: tuple[int, int],
    left_k: np.ndarray,
    left_dist: np.ndarray,
    right_k: np.ndarray,
    right_dist: np.ndarray,
    rotation: np.ndarray,
    translation: np.ndarray,
) -> list[float]:
    r1, r2, p1, p2, _q, _roi1, _roi2 = cv2.stereoRectify(
        cameraMatrix1=left_k,
        distCoeffs1=left_dist,
        cameraMatrix2=right_k,
        distCoeffs2=right_dist,
        imageSize=image_size,
        R=rotation,
        T=translation,
    )
    residuals: list[float] = []
    for left, right in zip(left_points, right_points):
        left_array = np.asarray(left, dtype=np.float32).reshape(-1, 1, 2)
        right_array = np.asarray(right, dtype=np.float32).reshape(-1, 1, 2)
        rect_left = cv2.undistortPoints(left_array, left_k, left_dist, R=r1, P=p1)
        rect_right = cv2.undistortPoints(right_array, right_k, right_dist, R=r2, P=p2)
        delta_y = rect_left.reshape(-1, 2)[:, 1] - rect_right.reshape(-1, 2)[:, 1]
        residuals.extend(abs(float(value)) for value in delta_y)
    return residuals
