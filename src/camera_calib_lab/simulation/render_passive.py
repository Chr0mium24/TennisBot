from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.targets.charuco import DEFAULT_CHARUCO_PARAMETERS
from camera_calib_lab.targets.charuco import generate_charuco_image
from camera_calib_lab.targets.checkerboard import DEFAULT_CHECKERBOARD_PARAMETERS
from camera_calib_lab.targets.checkerboard import generate_checkerboard_image


@dataclass(frozen=True)
class RenderedPassiveFrame:
    view_id: str
    path: Path
    pose_rvec: tuple[float, float, float]
    pose_tvec_m: tuple[float, float, float]
    projected_quad_px: tuple[tuple[float, float], ...]

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "view_id": self.view_id,
            "path": str(self.path),
            "pose_rvec": list(self.pose_rvec),
            "pose_tvec_m": list(self.pose_tvec_m),
            "projected_quad_px": [list(point) for point in self.projected_quad_px],
        }


@dataclass(frozen=True)
class RenderedStereoPassiveFrame:
    view_id: str
    left_path: Path
    right_path: Path
    target_pose_rvec: tuple[float, float, float]
    target_pose_tvec_m: tuple[float, float, float]
    left_projected_quad_px: tuple[tuple[float, float], ...]
    right_projected_quad_px: tuple[tuple[float, float], ...]

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "view_id": self.view_id,
            "left_path": str(self.left_path),
            "right_path": str(self.right_path),
            "target_pose_rvec": list(self.target_pose_rvec),
            "target_pose_tvec_m": list(self.target_pose_tvec_m),
            "left_projected_quad_px": [list(point) for point in self.left_projected_quad_px],
            "right_projected_quad_px": [list(point) for point in self.right_projected_quad_px],
        }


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


def render_camera_model_passive_views(
    spec: TargetSpec,
    output_dir: Path,
    view_count: int = 8,
    canvas_size: tuple[int, int] = (960, 720),
) -> tuple[list[Path], dict[str, Any]]:
    output_dir.mkdir(parents=True, exist_ok=True)
    base = render_passive_target_image(spec)
    source_quad = source_image_quad(base)
    board_corners = target_plane_corners_m(spec)
    camera_matrix = default_camera_matrix(canvas_size)
    distortion = np.zeros((5, 1), dtype=np.float64)
    frames: list[RenderedPassiveFrame] = []
    paths = []
    for index in range(view_count):
        rvec, tvec = passive_target_pose(index, view_count)
        dst = project_plane_corners(board_corners, rvec, tvec, camera_matrix, distortion)
        path = output_dir / f"view{index + 1:03d}.png"
        write_warped_target(base, source_quad, dst.astype(np.float32), canvas_size, path)
        frames.append(
            RenderedPassiveFrame(
                view_id=f"view{index + 1:03d}",
                path=path,
                pose_rvec=tuple(float(value) for value in rvec.reshape(-1).tolist()),
                pose_tvec_m=tuple(float(value) for value in tvec.reshape(-1).tolist()),
                projected_quad_px=tuple((float(x), float(y)) for x, y in dst.tolist()),
            )
        )
        paths.append(path)
    return paths, render_manifest(spec, canvas_size, camera_matrix, frames)


def render_camera_model_passive_stereo_views(
    spec: TargetSpec,
    output_dir: Path,
    view_count: int = 8,
    canvas_size: tuple[int, int] = (960, 720),
    baseline_m: float = 0.12,
) -> tuple[list[Path], list[Path], dict[str, Any]]:
    left_dir = output_dir / "left"
    right_dir = output_dir / "right"
    left_dir.mkdir(parents=True, exist_ok=True)
    right_dir.mkdir(parents=True, exist_ok=True)
    base = render_passive_target_image(spec)
    source_quad = source_image_quad(base)
    board_corners = target_plane_corners_m(spec)
    camera_matrix = default_camera_matrix(canvas_size)
    distortion = np.zeros((5, 1), dtype=np.float64)
    frames: list[RenderedStereoPassiveFrame] = []
    left_paths = []
    right_paths = []
    for index in range(view_count):
        rvec, left_tvec = passive_target_pose(index, view_count)
        right_tvec = left_tvec - np.asarray([[baseline_m], [0.0], [0.0]], dtype=np.float64)
        left_dst = project_plane_corners(board_corners, rvec, left_tvec, camera_matrix, distortion)
        right_dst = project_plane_corners(board_corners, rvec, right_tvec, camera_matrix, distortion)
        left_path = left_dir / f"view{index + 1:03d}.png"
        right_path = right_dir / f"view{index + 1:03d}.png"
        write_warped_target(base, source_quad, left_dst.astype(np.float32), canvas_size, left_path)
        write_warped_target(base, source_quad, right_dst.astype(np.float32), canvas_size, right_path)
        frames.append(
            RenderedStereoPassiveFrame(
                view_id=f"view{index + 1:03d}",
                left_path=left_path,
                right_path=right_path,
                target_pose_rvec=tuple(float(value) for value in rvec.reshape(-1).tolist()),
                target_pose_tvec_m=tuple(float(value) for value in left_tvec.reshape(-1).tolist()),
                left_projected_quad_px=tuple((float(x), float(y)) for x, y in left_dst.tolist()),
                right_projected_quad_px=tuple((float(x), float(y)) for x, y in right_dst.tolist()),
            )
        )
        left_paths.append(left_path)
        right_paths.append(right_path)
    return left_paths, right_paths, render_stereo_manifest(spec, canvas_size, camera_matrix, baseline_m, frames)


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


def source_image_quad(base: np.ndarray) -> np.ndarray:
    source_h, source_w = base.shape[:2]
    return np.asarray(
        [
            [0.0, 0.0],
            [source_w - 1.0, 0.0],
            [source_w - 1.0, source_h - 1.0],
            [0.0, source_h - 1.0],
        ],
        dtype=np.float32,
    )


def target_plane_corners_m(spec: TargetSpec) -> np.ndarray:
    if spec.target_type == "checkerboard":
        params = {**DEFAULT_CHECKERBOARD_PARAMETERS, **spec.parameters}
        width_m = (int(params["cols"]) + 1) * float(params["square_length_m"])
        height_m = (int(params["rows"]) + 1) * float(params["square_length_m"])
    elif spec.target_type == "charuco":
        params = {**DEFAULT_CHARUCO_PARAMETERS, **spec.parameters}
        width_m = int(params["squares_x"]) * float(params["square_length_m"])
        height_m = int(params["squares_y"]) * float(params["square_length_m"])
    else:
        raise ValueError(f"unsupported passive target type: {spec.target_type}")
    return np.asarray(
        [
            [-width_m / 2.0, -height_m / 2.0, 0.0],
            [width_m / 2.0, -height_m / 2.0, 0.0],
            [width_m / 2.0, height_m / 2.0, 0.0],
            [-width_m / 2.0, height_m / 2.0, 0.0],
        ],
        dtype=np.float64,
    )


def default_camera_matrix(canvas_size: tuple[int, int]) -> np.ndarray:
    width, height = canvas_size
    focal = 0.86 * max(width, height)
    return np.asarray(
        [
            [focal, 0.0, width / 2.0],
            [0.0, focal, height / 2.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


def passive_target_pose(index: int, count: int) -> tuple[np.ndarray, np.ndarray]:
    phase = index / max(1, count - 1)
    yaw = np.deg2rad(-18.0 + 36.0 * phase)
    pitch = np.deg2rad(10.0 * np.sin(index * 0.85))
    roll = np.deg2rad(-7.0 + 14.0 * ((index % 4) / 3.0))
    rotation = rotation_matrix_from_euler(roll, pitch, yaw)
    rvec, _ = cv2.Rodrigues(rotation)
    tvec = np.asarray(
        [
            [0.025 * np.sin(index * 0.9)],
            [0.018 * np.cos(index * 0.7)],
            [0.46 + 0.025 * np.sin(index * 0.45)],
        ],
        dtype=np.float64,
    )
    return rvec.astype(np.float64), tvec


def rotation_matrix_from_euler(roll: float, pitch: float, yaw: float) -> np.ndarray:
    cx, sx = np.cos(roll), np.sin(roll)
    cy, sy = np.cos(pitch), np.sin(pitch)
    cz, sz = np.cos(yaw), np.sin(yaw)
    rx = np.asarray([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=np.float64)
    ry = np.asarray([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
    rz = np.asarray([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    return rz @ ry @ rx


def project_plane_corners(
    corners: np.ndarray,
    rvec: np.ndarray,
    tvec: np.ndarray,
    camera_matrix: np.ndarray,
    distortion: np.ndarray,
) -> np.ndarray:
    projected, _ = cv2.projectPoints(corners, rvec, tvec, camera_matrix, distortion)
    return projected.reshape(-1, 2).astype(np.float64)


def render_manifest(
    spec: TargetSpec,
    canvas_size: tuple[int, int],
    camera_matrix: np.ndarray,
    frames: list[RenderedPassiveFrame],
) -> dict[str, Any]:
    return {
        "render_model": "pinhole_camera_plane_projection",
        "target": spec.to_json_dict(),
        "image_size_px": [int(canvas_size[0]), int(canvas_size[1])],
        "camera_matrix": camera_matrix.tolist(),
        "distortion_coefficients": [0.0, 0.0, 0.0, 0.0, 0.0],
        "frames": [frame.to_json_dict() for frame in frames],
    }


def render_stereo_manifest(
    spec: TargetSpec,
    canvas_size: tuple[int, int],
    camera_matrix: np.ndarray,
    baseline_m: float,
    frames: list[RenderedStereoPassiveFrame],
) -> dict[str, Any]:
    return {
        "render_model": "pinhole_stereo_plane_projection",
        "target": spec.to_json_dict(),
        "image_size_px": [int(canvas_size[0]), int(canvas_size[1])],
        "camera_matrix": camera_matrix.tolist(),
        "distortion_coefficients": [0.0, 0.0, 0.0, 0.0, 0.0],
        "baseline_m": float(baseline_m),
        "frames": [frame.to_json_dict() for frame in frames],
    }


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
