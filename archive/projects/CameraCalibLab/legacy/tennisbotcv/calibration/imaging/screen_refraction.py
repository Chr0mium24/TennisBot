from __future__ import annotations

import cv2
import numpy as np


def apply_screen_refraction_surrogate(
    image: np.ndarray,
    board_corners: np.ndarray,
    strength_px: float,
) -> np.ndarray:
    """Apply a subpixel non-homographic screen-refraction surrogate.

    This is not a full cover-glass ray trace. It is a controlled first-order
    warp used to test whether screen-induced non-homographic deformation can
    dominate sub-0.01 px calibration targets.
    """

    if abs(strength_px) < 1e-12:
        return image
    height, width = image.shape[:2]
    center = np.mean(board_corners, axis=0)
    span = np.ptp(board_corners, axis=0)
    half_span = np.maximum(span * 0.5, 1.0)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    x_norm = np.clip((xx - float(center[0])) / float(half_span[0]), -1.8, 1.8)
    y_norm = np.clip((yy - float(center[1])) / float(half_span[1]), -1.8, 1.8)
    radius2 = x_norm * x_norm + y_norm * y_norm
    dx = float(strength_px) * x_norm * (0.55 * radius2 + 0.18 * y_norm)
    dy = float(strength_px) * y_norm * (0.35 * radius2 - 0.12 * x_norm)
    map_x = (xx - dx).astype(np.float32)
    map_y = (yy - dy).astype(np.float32)
    return cv2.remap(
        image.astype(np.float32),
        map_x,
        map_y,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REFLECT101,
    ).astype(np.float32)
