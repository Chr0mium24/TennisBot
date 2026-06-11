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


def render_warped_passive_stereo_views(
    spec: TargetSpec,
    output_dir: Path,
    view_count: int = 8,
    canvas_size: tuple[int, int] = (960, 720),
    disparity_px: float = 34.0,
) -> tuple[list[Path], list[Path]]:
    left_dir = output_dir / "left"
    right_dir = output_dir / "right"
    left_dir.mkdir(parents=True, exist_ok=True)
    right_dir.mkdir(parents=True, exist_ok=True)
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
    left_paths = []
    right_paths = []
    for index in range(view_count):
        left_quad = destination_quad(index, view_count, canvas_size)
        right_quad = stereo_right_quad(left_quad, index, disparity_px)
        left_path = left_dir / f"view{index + 1:03d}.png"
        right_path = right_dir / f"view{index + 1:03d}.png"
        write_warped_target(base, src, left_quad, canvas_size, left_path)
        write_warped_target(base, src, right_quad, canvas_size, right_path)
        left_paths.append(left_path)
        right_paths.append(right_path)
    return left_paths, right_paths


def write_warped_target(
    base: np.ndarray,
    src: np.ndarray,
    dst: np.ndarray,
    canvas_size: tuple[int, int],
    path: Path,
) -> None:
    homography = cv2.getPerspectiveTransform(src, dst)
    canvas = np.full((canvas_size[1], canvas_size[0]), 220, dtype=np.uint8)
    warped = cv2.warpPerspective(base, homography, canvas_size, flags=cv2.INTER_LINEAR, borderValue=220)
    mask = cv2.warpPerspective(np.full_like(base, 255), homography, canvas_size, flags=cv2.INTER_NEAREST)
    canvas[mask > 0] = warped[mask > 0]
    if not cv2.imwrite(str(path), canvas):
        raise RuntimeError(f"failed to write rendered passive view: {path}")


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


def stereo_right_quad(left_quad: np.ndarray, index: int, disparity_px: float) -> np.ndarray:
    right = left_quad.copy()
    right[:, 0] -= disparity_px + 4.0 * np.sin(index * 0.6)
    right[:, 1] += np.asarray(
        [
            1.5 * np.sin(index * 0.3),
            1.0 * np.cos(index * 0.4),
            -1.5 * np.sin(index * 0.5),
            -1.0 * np.cos(index * 0.2),
        ],
        dtype=np.float32,
    )
    return right
