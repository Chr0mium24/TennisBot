from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.targets.charuco import generate_charuco_image
from camera_calib_lab.targets.checkerboard import generate_checkerboard_image


def render_passive_target_image(spec: TargetSpec) -> np.ndarray:
    if spec.target_type == "charuco":
        return generate_charuco_image(spec, image_size=(1000, 760), margin_px=50)
    if spec.target_type == "checkerboard":
        return generate_checkerboard_image(spec, square_px=70, margin_px=40)
    raise ValueError(f"unsupported passive target type: {spec.target_type}")


def render_warped_passive_views(
    spec: TargetSpec,
    output_dir: Path,
    view_count: int = 8,
    canvas_size: tuple[int, int] = (960, 720),
) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    base = render_passive_target_image(spec)
    source_h, source_w = base.shape[:2]
    src = np.asarray(
        [
            [0.0, 0.0],
            [source_w - 1.0, 0.0],
            [source_w - 1.0, source_h - 1.0],
            [0.0, source_h - 1.0],
        ],
        dtype=np.float32,
    )
    paths = []
    for index in range(view_count):
        dst = destination_quad(index, view_count, canvas_size)
        homography = cv2.getPerspectiveTransform(src, dst)
        canvas = np.full((canvas_size[1], canvas_size[0]), 220, dtype=np.uint8)
        warped = cv2.warpPerspective(base, homography, canvas_size, flags=cv2.INTER_LINEAR, borderValue=220)
        mask = cv2.warpPerspective(np.full_like(base, 255), homography, canvas_size, flags=cv2.INTER_NEAREST)
        canvas[mask > 0] = warped[mask > 0]
        path = output_dir / f"view{index + 1:03d}.png"
        if not cv2.imwrite(str(path), canvas):
            raise RuntimeError(f"failed to write rendered passive view: {path}")
        paths.append(path)
    return paths


def destination_quad(index: int, count: int, canvas_size: tuple[int, int]) -> np.ndarray:
    width, height = canvas_size
    phase = index / max(1, count - 1)
    margin_x = 120 + 20 * np.sin(index * 0.7)
    margin_y = 95 + 18 * np.cos(index * 0.5)
    tilt = 35 * (phase - 0.5)
    skew = 24 * np.sin(index * 0.9)
    left = margin_x + 18 * np.sin(index)
    right = width - margin_x + 14 * np.cos(index)
    top = margin_y + tilt
    bottom = height - margin_y - tilt
    return np.asarray(
        [
            [left + skew, top],
            [right - skew, top + 18 * np.sin(index * 0.4)],
            [right + skew, bottom],
            [left - skew, bottom + 16 * np.cos(index * 0.3)],
        ],
        dtype=np.float32,
    )
