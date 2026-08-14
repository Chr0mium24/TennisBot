#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import itertools
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np


CALIBRATION_CRITERIA = (
    cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
    200,
    1e-12,
)


@dataclass(frozen=True)
class CameraProfile:
    name: str
    width: int
    height: int
    hfov_deg: float
    vfov_deg: float
    pixel_pitch_um: float
    dist_coeffs: tuple[float, float, float, float, float]


@dataclass(frozen=True)
class BoardConfig:
    squares_x: int = 11
    squares_y: int = 8
    square_length_m: float = 0.04
    marker_length_m: float = 0.028
    dictionary: str = "DICT_4X4_100"
    texture_square_px: int = 140


@dataclass(frozen=True)
class RenderCondition:
    blur_sigma_px: float = 0.8
    motion_blur_px: int = 0
    read_noise_e: float = 2.0
    full_well_e: float = 9000.0
    shot_noise: bool = True
    bit_depth: int = 10
    gamma: float = 2.2
    exposure: float = 0.82
    black_level: float = 0.01
    vignetting: float = 0.18
    jpeg_quality: int = 0
    distortion_scale: float = 1.0


@dataclass(frozen=True)
class RunConfig:
    camera_profile: str
    image_width: int
    image_height: int
    num_views: int
    min_corners: int
    min_valid_views: int
    seed: int
    intrinsic_guess: bool
    calibration_model: str
    refinement: str
    saddle_patch_radius: int
    saddle_iterations: int
    saddle_rounds: int


def main() -> int:
    return run_charuco_rehearsal(parse_args())


def run_charuco_rehearsal(args: argparse.Namespace) -> int:
    profile = make_camera_profile(args.profile, args.width, args.height)
    board_config = BoardConfig(
        squares_x=args.squares_x,
        squares_y=args.squares_y,
        square_length_m=args.square_length,
        marker_length_m=args.marker_length,
        texture_square_px=args.texture_square_px,
        dictionary=args.dictionary,
    )
    base_condition = RenderCondition(
        blur_sigma_px=args.blur_sigma,
        motion_blur_px=args.motion_blur,
        read_noise_e=args.read_noise,
        full_well_e=args.full_well,
        shot_noise=not args.no_shot_noise,
        bit_depth=args.bit_depth,
        gamma=args.gamma,
        exposure=args.exposure,
        black_level=args.black_level,
        vignetting=args.vignetting,
        jpeg_quality=args.jpeg_quality,
        distortion_scale=args.distortion_scale,
    )
    run_config = RunConfig(
        camera_profile=args.profile,
        image_width=args.width,
        image_height=args.height,
        num_views=args.num_views,
        min_corners=args.min_corners,
        min_valid_views=args.min_valid_views,
        seed=args.seed,
        intrinsic_guess=args.intrinsic_guess,
        calibration_model=args.calibration_model,
        refinement=args.refinement,
        saddle_patch_radius=args.saddle_patch_radius,
        saddle_iterations=args.saddle_iterations,
        saddle_rounds=args.saddle_rounds,
    )

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.sensitivity == "none":
        result = run_condition(
            profile=profile,
            board_config=board_config,
            run_config=run_config,
            condition=base_condition,
            output_dir=output_dir,
            write_images=not args.no_images,
            condition_name="baseline",
        )
        write_single_run_summary(output_dir / "summary.md", result)
    else:
        results = run_sensitivity(
            profile=profile,
            board_config=board_config,
            run_config=run_config,
            base_condition=base_condition,
            output_dir=output_dir,
            mode=args.sensitivity,
            write_images=not args.no_images,
        )
        write_sensitivity_summary(output_dir / "summary.md", results)

    print(f"saved={output_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render synthetic ChArUco calibration images with distortion, blur, noise, and a small ISP model."
    )
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/latest")
    parser.add_argument("--profile", choices=["wide", "tele"], default="wide")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--num-views", type=int, default=24)
    parser.add_argument("--seed", type=int, default=20260609)
    parser.add_argument("--min-corners", type=int, default=18)
    parser.add_argument("--min-valid-views", type=int, default=8)
    parser.add_argument("--squares-x", type=int, default=11)
    parser.add_argument("--squares-y", type=int, default=8)
    parser.add_argument("--square-length", type=float, default=0.04)
    parser.add_argument("--marker-length", type=float, default=0.028)
    parser.add_argument("--texture-square-px", type=int, default=140)
    parser.add_argument("--dictionary", default="DICT_4X4_100")
    parser.add_argument("--blur-sigma", type=float, default=0.8)
    parser.add_argument("--motion-blur", type=int, default=0)
    parser.add_argument("--read-noise", type=float, default=2.0)
    parser.add_argument("--full-well", type=float, default=9000.0)
    parser.add_argument("--no-shot-noise", action="store_true")
    parser.add_argument("--bit-depth", type=int, default=10)
    parser.add_argument("--gamma", type=float, default=2.2)
    parser.add_argument("--exposure", type=float, default=0.82)
    parser.add_argument("--black-level", type=float, default=0.01)
    parser.add_argument("--vignetting", type=float, default=0.18)
    parser.add_argument("--jpeg-quality", type=int, default=0, help="0 disables JPEG recompression.")
    parser.add_argument("--distortion-scale", type=float, default=1.0)
    parser.add_argument(
        "--calibration-model",
        choices=["standard5", "rational8"],
        default="standard5",
    )
    parser.add_argument("--no-intrinsic-guess", dest="intrinsic_guess", action="store_false")
    parser.set_defaults(intrinsic_guess=True)
    parser.add_argument("--sensitivity", choices=["none", "fast", "full"], default="none")
    parser.add_argument(
        "--refinement",
        choices=["none", "saddle", "target"],
        default="saddle",
        help="Model-based refinement after the OpenCV ChArUco baseline.",
    )
    parser.add_argument("--saddle-patch-radius", type=int, default=8)
    parser.add_argument("--saddle-iterations", type=int, default=15)
    parser.add_argument("--saddle-rounds", type=int, default=2)
    parser.add_argument("--no-images", action="store_true", help="Do not save generated images/annotations.")
    return parser.parse_args()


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
    return np.array(
        [
            [fx, 0.0, (profile.width - 1.0) / 2.0],
            [0.0, fy, (profile.height - 1.0) / 2.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


def run_sensitivity(
    profile: CameraProfile,
    board_config: BoardConfig,
    run_config: RunConfig,
    base_condition: RenderCondition,
    output_dir: Path,
    mode: str,
    write_images: bool,
) -> list[dict[str, Any]]:
    blur_values = [0.0, 0.8, 1.6] if mode == "fast" else [0.0, 0.5, 1.0, 1.8, 2.6]
    read_noise_values = [1.0, 6.0] if mode == "fast" else [0.5, 2.0, 6.0, 12.0]
    distortion_values = [0.7, 1.0, 1.3] if mode == "fast" else [0.5, 0.8, 1.0, 1.25, 1.5]
    results: list[dict[str, Any]] = []
    grid = list(itertools.product(blur_values, read_noise_values, distortion_values))
    for index, (blur_sigma, read_noise, distortion_scale) in enumerate(grid, start=1):
        condition = replace(
            base_condition,
            blur_sigma_px=blur_sigma,
            read_noise_e=read_noise,
            distortion_scale=distortion_scale,
        )
        name = f"b{blur_sigma:.1f}_rn{read_noise:.1f}_d{distortion_scale:.1f}".replace(".", "p")
        condition_output = output_dir / name
        print(f"[{index}/{len(grid)}] condition={name}", flush=True)
        result = run_condition(
            profile=profile,
            board_config=board_config,
            run_config=run_config,
            condition=condition,
            output_dir=condition_output,
            write_images=write_images,
            condition_name=name,
        )
        results.append(result)
    (output_dir / "sensitivity_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


def run_condition(
    profile: CameraProfile,
    board_config: BoardConfig,
    run_config: RunConfig,
    condition: RenderCondition,
    output_dir: Path,
    write_images: bool,
    condition_name: str,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    image_dir = output_dir / "images"
    annotation_dir = output_dir / "annotations"
    if write_images:
        image_dir.mkdir(parents=True, exist_ok=True)
        annotation_dir.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(run_config.seed)
    board, texture = create_board(board_config)
    camera_matrix = camera_matrix_from_fov(profile)
    dist_coeffs = np.asarray(profile.dist_coeffs, dtype=np.float64) * condition.distortion_scale
    poses = generate_poses(
        board=board,
        board_config=board_config,
        camera_matrix=camera_matrix,
        dist_coeffs=dist_coeffs,
        image_size=(profile.width, profile.height),
        count=run_config.num_views,
        rng=rng,
        profile_name=profile.name,
    )
    detector = create_detector(board)

    all_corners: list[np.ndarray] = []
    all_ids: list[np.ndarray] = []
    valid_images: list[np.ndarray] = []
    valid_truth_poses: list[dict[str, np.ndarray]] = []
    per_view: list[dict[str, Any]] = []
    true_corner_errors: list[float] = []

    for index, pose in enumerate(poses):
        image = render_charuco_view(
            board_config=board_config,
            texture=texture,
            camera_matrix=camera_matrix,
            dist_coeffs=dist_coeffs,
            image_size=(profile.width, profile.height),
            rvec=pose["rvec"],
            tvec=pose["tvec"],
            condition=condition,
            rng=rng,
        )
        corners, ids, marker_corners, marker_ids = detector.detectBoard(image)
        corner_count = 0 if ids is None else int(len(ids))
        view_row: dict[str, Any] = {
            "index": index,
            "status": "skipped",
            "corners": corner_count,
            "pose": {
                "rvec": pose["rvec"].reshape(-1).tolist(),
                "tvec": pose["tvec"].reshape(-1).tolist(),
            },
        }
        if ids is not None and corners is not None and corner_count >= run_config.min_corners:
            errors = charuco_truth_errors(board, corners, ids, pose["rvec"], pose["tvec"], camera_matrix, dist_coeffs)
            view_row.update(
                {
                    "status": "used",
                    "corner_truth_rms_px": rms(errors),
                    "corner_truth_p95_px": percentile(errors, 95),
                }
            )
            true_corner_errors.extend(float(value) for value in errors)
            all_corners.append(corners)
            all_ids.append(ids)
            valid_images.append(image)
            valid_truth_poses.append(pose)
        per_view.append(view_row)

        if write_images:
            image_path = image_dir / f"view_{index:03d}.jpg"
            cv2.imwrite(str(image_path), image, [int(cv2.IMWRITE_JPEG_QUALITY), 94])
            annotated = image.copy()
            if marker_corners is not None and marker_ids is not None:
                cv2.aruco.drawDetectedMarkers(annotated, marker_corners, marker_ids)
            if corners is not None and ids is not None:
                cv2.aruco.drawDetectedCornersCharuco(annotated, corners, ids)
            cv2.imwrite(str(annotation_dir / image_path.name), annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 90])

    result: dict[str, Any] = {
        "condition_name": condition_name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "run_config": asdict(run_config),
        "board_config": asdict(board_config),
        "condition": asdict(condition),
        "truth": {
            "camera_matrix": camera_matrix.tolist(),
            "dist_coeffs": dist_coeffs.reshape(-1).tolist(),
            "focal_length_mm": {
                "fx": float(camera_matrix[0, 0] * profile.pixel_pitch_um / 1000.0),
                "fy": float(camera_matrix[1, 1] * profile.pixel_pitch_um / 1000.0),
            },
        },
        "detection": {
            "valid_views": len(all_corners),
            "requested_views": len(poses),
            "valid_ratio": safe_div(len(all_corners), len(poses)),
            "total_valid_corners": int(sum(len(ids) for ids in all_ids)),
            "corner_truth_rms_px": rms(true_corner_errors),
            "corner_truth_p95_px": percentile(true_corner_errors, 95),
            "corner_truth_max_px": max(true_corner_errors) if true_corner_errors else None,
        },
        "per_view": per_view,
    }

    if len(all_corners) < run_config.min_valid_views:
        result["calibration"] = {
            "status": "blocked",
            "reason": f"valid_views={len(all_corners)} < min_valid_views={run_config.min_valid_views}",
        }
    else:
        try:
            calibration = calibrate_charuco(
                board=board,
                charuco_corners=all_corners,
                charuco_ids=all_ids,
                image_size=(profile.width, profile.height),
                camera_matrix_guess=camera_matrix if run_config.intrinsic_guess else None,
                model=run_config.calibration_model,
            )
            result["calibration"] = summarize_calibration(
                calibration=calibration,
                truth_camera_matrix=camera_matrix,
                truth_dist_coeffs=dist_coeffs,
                board=board,
                charuco_corners=all_corners,
                charuco_ids=all_ids,
            )
            if run_config.refinement == "saddle":
                result["model_refinement"] = run_saddle_refinement(
                    board=board,
                    board_config=board_config,
                    images=valid_images,
                    initial_corners=all_corners,
                    charuco_ids=all_ids,
                    truth_poses=valid_truth_poses,
                    truth_camera_matrix=camera_matrix,
                    truth_dist_coeffs=dist_coeffs,
                    initial_camera_matrix=result["calibration"]["camera_matrix"],
                    initial_dist_coeffs=result["calibration"]["dist_coeffs"],
                    image_size=(profile.width, profile.height),
                    patch_radius=run_config.saddle_patch_radius,
                    max_iterations=run_config.saddle_iterations,
                    rounds=run_config.saddle_rounds,
                    calibration_model=run_config.calibration_model,
                )
            elif run_config.refinement == "target":
                result["model_refinement"] = run_target_refinement(
                    board=board,
                    board_config=board_config,
                    texture=texture,
                    images=valid_images,
                    initial_corners=all_corners,
                    charuco_ids=all_ids,
                    truth_poses=valid_truth_poses,
                    truth_camera_matrix=camera_matrix,
                    truth_dist_coeffs=dist_coeffs,
                    initial_camera_matrix=result["calibration"]["camera_matrix"],
                    initial_dist_coeffs=result["calibration"]["dist_coeffs"],
                    image_size=(profile.width, profile.height),
                    patch_radius=run_config.saddle_patch_radius,
                    max_iterations=run_config.saddle_iterations,
                    rounds=run_config.saddle_rounds,
                    calibration_model=run_config.calibration_model,
                )
        except cv2.error as exc:
            result["calibration"] = {
                "status": "blocked",
                "reason": "opencv calibration failed, usually because this condition has too few residuals",
                "opencv_error": str(exc).splitlines()[0],
            }
    if len(all_corners) >= run_config.min_valid_views:
        result["oracle_floor"] = run_oracle_projection_calibration(
            board=board,
            charuco_ids=all_ids,
            truth_poses=valid_truth_poses,
            truth_camera_matrix=camera_matrix,
            truth_dist_coeffs=dist_coeffs,
            image_size=(profile.width, profile.height),
            calibration_model=run_config.calibration_model,
        )
    result["bottleneck"] = classify_bottleneck(result)
    (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def create_board(board_config: BoardConfig) -> tuple[cv2.aruco.CharucoBoard, np.ndarray]:
    dictionary_id = getattr(cv2.aruco, board_config.dictionary)
    dictionary = cv2.aruco.getPredefinedDictionary(dictionary_id)
    board = cv2.aruco.CharucoBoard(
        (board_config.squares_x, board_config.squares_y),
        board_config.square_length_m,
        board_config.marker_length_m,
        dictionary,
    )
    texture_size = (
        board_config.squares_x * board_config.texture_square_px,
        board_config.squares_y * board_config.texture_square_px,
    )
    texture = board.generateImage(texture_size, marginSize=0)
    return board, texture


def create_detector(board: cv2.aruco.CharucoBoard) -> cv2.aruco.CharucoDetector:
    detector_params = cv2.aruco.DetectorParameters()
    detector_params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector_params.cornerRefinementWinSize = 5
    detector_params.cornerRefinementMaxIterations = 80
    detector_params.cornerRefinementMinAccuracy = 0.001
    charuco_params = cv2.aruco.CharucoParameters()
    return cv2.aruco.CharucoDetector(board, charuco_params, detector_params)


def generate_poses(
    board: cv2.aruco.CharucoBoard,
    board_config: BoardConfig,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    image_size: tuple[int, int],
    count: int,
    rng: np.random.Generator,
    profile_name: str,
) -> list[dict[str, np.ndarray]]:
    width, height = image_size
    board_w = board_config.squares_x * board_config.square_length_m
    board_h = board_config.squares_y * board_config.square_length_m
    board_center = np.array([[board_w / 2.0], [board_h / 2.0], [0.0]], dtype=np.float64)
    outer_points = np.array(
        [
            [0.0, 0.0, 0.0],
            [board_w, 0.0, 0.0],
            [board_w, board_h, 0.0],
            [0.0, board_h, 0.0],
        ],
        dtype=np.float64,
    )
    poses: list[dict[str, np.ndarray]] = []
    distance_range = (0.55, 1.55) if profile_name == "wide" else (0.9, 2.4)
    max_offset = 0.28 if profile_name == "wide" else 0.14

    attempts = 0
    while len(poses) < count and attempts < count * 250:
        attempts += 1
        z = float(rng.uniform(*distance_range))
        center = np.array(
            [
                [float(rng.uniform(-max_offset, max_offset) * z)],
                [float(rng.uniform(-max_offset * 0.7, max_offset * 0.7) * z)],
                [z],
            ],
            dtype=np.float64,
        )
        yaw = float(rng.uniform(-38.0, 38.0))
        pitch = float(rng.uniform(-32.0, 32.0))
        roll = float(rng.uniform(-14.0, 14.0))
        rotation = euler_to_rotation(math.radians(pitch), math.radians(yaw), math.radians(roll))
        tvec = center - rotation @ board_center
        rvec, _ = cv2.Rodrigues(rotation)
        projected, _ = cv2.projectPoints(outer_points, rvec, tvec, camera_matrix, dist_coeffs)
        projected_2d = projected.reshape(-1, 2)
        if not is_pose_usable(projected_2d, width, height):
            continue
        charuco_points = board.getChessboardCorners()
        projected_corners, _ = cv2.projectPoints(charuco_points, rvec, tvec, camera_matrix, dist_coeffs)
        visible = count_inside(projected_corners.reshape(-1, 2), width, height, margin=8)
        if visible < 0.55 * len(charuco_points):
            continue
        poses.append({"rvec": rvec.astype(np.float64), "tvec": tvec.astype(np.float64)})

    if len(poses) < count:
        raise RuntimeError(f"Only generated {len(poses)} usable poses out of requested {count}.")
    return poses


def euler_to_rotation(pitch: float, yaw: float, roll: float) -> np.ndarray:
    rx = np.array(
        [
            [1.0, 0.0, 0.0],
            [0.0, math.cos(pitch), -math.sin(pitch)],
            [0.0, math.sin(pitch), math.cos(pitch)],
        ],
        dtype=np.float64,
    )
    ry = np.array(
        [
            [math.cos(yaw), 0.0, math.sin(yaw)],
            [0.0, 1.0, 0.0],
            [-math.sin(yaw), 0.0, math.cos(yaw)],
        ],
        dtype=np.float64,
    )
    rz = np.array(
        [
            [math.cos(roll), -math.sin(roll), 0.0],
            [math.sin(roll), math.cos(roll), 0.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    return rz @ ry @ rx


def is_pose_usable(projected: np.ndarray, width: int, height: int) -> bool:
    margin = 12
    if np.any(projected[:, 0] < -margin) or np.any(projected[:, 0] >= width + margin):
        return False
    if np.any(projected[:, 1] < -margin) or np.any(projected[:, 1] >= height + margin):
        return False
    area = abs(cv2.contourArea(projected.astype(np.float32)))
    return area > 0.035 * width * height


def count_inside(points: np.ndarray, width: int, height: int, margin: int) -> int:
    mask = (
        (points[:, 0] >= margin)
        & (points[:, 0] < width - margin)
        & (points[:, 1] >= margin)
        & (points[:, 1] < height - margin)
    )
    return int(np.count_nonzero(mask))


def render_charuco_view(
    board_config: BoardConfig,
    texture: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    image_size: tuple[int, int],
    rvec: np.ndarray,
    tvec: np.ndarray,
    condition: RenderCondition,
    rng: np.random.Generator,
) -> np.ndarray:
    width, height = image_size
    board_w = board_config.squares_x * board_config.square_length_m
    board_h = board_config.squares_y * board_config.square_length_m
    grid_x, grid_y = np.meshgrid(
        np.arange(width, dtype=np.float32),
        np.arange(height, dtype=np.float32),
    )
    pixels = np.stack([grid_x, grid_y], axis=-1).reshape(-1, 1, 2)
    undistorted = cv2.undistortPoints(pixels, camera_matrix, dist_coeffs).reshape(height, width, 2)
    x_norm = undistorted[..., 0]
    y_norm = undistorted[..., 1]
    rotation, _ = cv2.Rodrigues(rvec)
    rotation_t = rotation.T
    t = tvec.reshape(3)
    rt_t = rotation_t @ t
    denom = rotation_t[2, 0] * x_norm + rotation_t[2, 1] * y_norm + rotation_t[2, 2]
    denom = np.where(np.abs(denom) < 1e-9, np.nan, denom)
    scale = rt_t[2] / denom
    cam_x = scale * x_norm - t[0]
    cam_y = scale * y_norm - t[1]
    cam_z = scale - t[2]
    board_x = rotation_t[0, 0] * cam_x + rotation_t[0, 1] * cam_y + rotation_t[0, 2] * cam_z
    board_y = rotation_t[1, 0] * cam_x + rotation_t[1, 1] * cam_y + rotation_t[1, 2] * cam_z

    tex_h, tex_w = texture.shape[:2]
    map_x = (board_x / board_w * (tex_w - 1)).astype(np.float32)
    map_y = (board_y / board_h * (tex_h - 1)).astype(np.float32)
    invalid = (
        ~np.isfinite(map_x)
        | ~np.isfinite(map_y)
        | (scale <= 0)
        | (board_x < 0.0)
        | (board_x > board_w)
        | (board_y < 0.0)
        | (board_y > board_h)
    )
    map_x[invalid] = -1.0
    map_y[invalid] = -1.0
    rendered = cv2.remap(
        texture,
        map_x,
        map_y,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=152,
    )
    linear = rendered.astype(np.float32) / 255.0
    linear = apply_optics(linear, condition)
    return apply_sensor_isp(linear, condition, rng)


def apply_optics(image: np.ndarray, condition: RenderCondition) -> np.ndarray:
    result = image.copy()
    if condition.blur_sigma_px > 0:
        result = cv2.GaussianBlur(result, (0, 0), condition.blur_sigma_px)
    if condition.motion_blur_px > 1:
        size = int(condition.motion_blur_px)
        if size % 2 == 0:
            size += 1
        kernel = np.zeros((size, size), dtype=np.float32)
        kernel[size // 2, :] = 1.0 / size
        result = cv2.filter2D(result, -1, kernel)
    if condition.vignetting > 0:
        height, width = result.shape[:2]
        x = np.linspace(-1.0, 1.0, width, dtype=np.float32)
        y = np.linspace(-1.0, 1.0, height, dtype=np.float32)
        xx, yy = np.meshgrid(x, y)
        radius2 = xx * xx + yy * yy
        vignette = 1.0 - condition.vignetting * np.clip(radius2, 0.0, 1.6)
        result *= np.clip(vignette, 0.25, 1.0)
    return np.clip(result, 0.0, 1.0)


def apply_sensor_isp(image: np.ndarray, condition: RenderCondition, rng: np.random.Generator) -> np.ndarray:
    linear = np.clip(image * condition.exposure, 0.0, 1.0)
    signal_e = linear * condition.full_well_e
    if condition.shot_noise:
        signal_e = rng.poisson(np.clip(signal_e, 0.0, condition.full_well_e)).astype(np.float32)
    if condition.read_noise_e > 0:
        signal_e = signal_e + rng.normal(0.0, condition.read_noise_e, size=signal_e.shape).astype(np.float32)
    linear_noisy = np.clip(signal_e / condition.full_well_e + condition.black_level, 0.0, 1.0)
    levels = float((1 << condition.bit_depth) - 1)
    quantized = np.round(linear_noisy * levels) / levels
    gamma_encoded = np.power(np.clip(quantized, 0.0, 1.0), 1.0 / condition.gamma)
    mono8 = np.clip(np.round(gamma_encoded * 255.0), 0, 255).astype(np.uint8)
    bayer = make_rggb_bayer(mono8)
    bgr = cv2.cvtColor(bayer, cv2.COLOR_BayerRG2BGR)
    if condition.jpeg_quality > 0:
        ok, encoded = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(condition.jpeg_quality)])
        if ok:
            bgr = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    return bgr


def make_rggb_bayer(mono8: np.ndarray) -> np.ndarray:
    bayer = mono8.copy()
    return bayer


def charuco_truth_errors(
    board: cv2.aruco.CharucoBoard,
    corners: np.ndarray,
    ids: np.ndarray,
    rvec: np.ndarray,
    tvec: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> np.ndarray:
    chessboard_corners = board.getChessboardCorners()
    projected, _ = cv2.projectPoints(chessboard_corners, rvec, tvec, camera_matrix, dist_coeffs)
    projected = projected.reshape(-1, 2)
    errors = []
    for corner, marker_id in zip(corners.reshape(-1, 2), ids.reshape(-1)):
        truth = projected[int(marker_id)]
        errors.append(float(np.linalg.norm(corner - truth)))
    return np.asarray(errors, dtype=np.float64)


def run_saddle_refinement(
    board: cv2.aruco.CharucoBoard,
    board_config: BoardConfig,
    images: list[np.ndarray],
    initial_corners: list[np.ndarray],
    charuco_ids: list[np.ndarray],
    truth_poses: list[dict[str, np.ndarray]],
    truth_camera_matrix: np.ndarray,
    truth_dist_coeffs: np.ndarray,
    initial_camera_matrix: list[list[float]],
    initial_dist_coeffs: list[float],
    image_size: tuple[int, int],
    patch_radius: int,
    max_iterations: int,
    rounds: int,
    calibration_model: str,
) -> dict[str, Any]:
    working_corners = [corners.copy().astype(np.float32) for corners in initial_corners]
    working_k = np.asarray(initial_camera_matrix, dtype=np.float64)
    working_dist = np.asarray(initial_dist_coeffs, dtype=np.float64).reshape(-1, 1)
    rounds_summary: list[dict[str, Any]] = []
    final_calibration: tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]] | None = None

    for round_index in range(rounds):
        refined_corners: list[np.ndarray] = []
        round_truth_errors: list[float] = []
        accepted = 0
        rejected = 0
        pose_failures = 0
        center_std_values: list[float] = []
        cost_ratios: list[float] = []

        for image, corners, ids, truth_pose in zip(images, working_corners, charuco_ids, truth_poses):
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float64) / 255.0
            object_points = object_points_for_ids(board, ids)
            image_points = corners.reshape(-1, 2).astype(np.float64)
            pose = estimate_view_pose(object_points, image_points, working_k, working_dist)
            if pose is None:
                pose_failures += 1
                refined_corners.append(corners)
                errors = charuco_truth_errors(
                    board,
                    corners,
                    ids,
                    truth_pose["rvec"],
                    truth_pose["tvec"],
                    truth_camera_matrix,
                    truth_dist_coeffs,
                )
                round_truth_errors.extend(float(value) for value in errors)
                continue

            rvec, tvec = pose
            view_refined = corners.copy().astype(np.float32)
            for corner_index, (corner, marker_id) in enumerate(zip(corners.reshape(-1, 2), ids.reshape(-1))):
                basis = project_local_corner_basis(
                    board=board,
                    board_config=board_config,
                    marker_id=int(marker_id),
                    rvec=rvec,
                    tvec=tvec,
                    camera_matrix=working_k,
                    dist_coeffs=working_dist,
                )
                if basis is None:
                    rejected += 1
                    continue
                fit = refine_saddle_corner(
                    gray=gray,
                    initial_xy=corner.astype(np.float64),
                    axis_x=basis[0],
                    axis_y=basis[1],
                    patch_radius=patch_radius,
                    max_iterations=max_iterations,
                )
                if fit["status"] != "ok":
                    rejected += 1
                    continue
                displacement = float(np.linalg.norm(np.asarray(fit["xy"]) - corner))
                if displacement > max(2.5, patch_radius * 0.45):
                    rejected += 1
                    continue
                view_refined[corner_index, 0, 0] = float(fit["xy"][0])
                view_refined[corner_index, 0, 1] = float(fit["xy"][1])
                accepted += 1
                if fit["center_std_px"] is not None:
                    center_std_values.append(float(fit["center_std_px"]))
                if fit["cost_before"] > 0:
                    cost_ratios.append(float(fit["cost_after"] / fit["cost_before"]))

            refined_corners.append(view_refined)
            errors = charuco_truth_errors(
                board,
                view_refined,
                ids,
                truth_pose["rvec"],
                truth_pose["tvec"],
                truth_camera_matrix,
                truth_dist_coeffs,
            )
            round_truth_errors.extend(float(value) for value in errors)

        try:
            final_calibration = calibrate_charuco(
                board=board,
                charuco_corners=refined_corners,
                charuco_ids=charuco_ids,
                image_size=image_size,
                camera_matrix_guess=working_k,
                dist_coeffs_guess=working_dist,
                model=calibration_model,
            )
            working_k = final_calibration[1].copy()
            working_dist = final_calibration[2].copy()
        except cv2.error as exc:
            rounds_summary.append(
                {
                    "round": round_index + 1,
                    "status": "blocked",
                    "reason": str(exc).splitlines()[0],
                    "accepted_corners": accepted,
                    "rejected_corners": rejected,
                    "pose_failures": pose_failures,
                    "corner_truth_rms_px": rms(round_truth_errors),
                    "corner_truth_p95_px": percentile(round_truth_errors, 95),
                }
            )
            working_corners = refined_corners
            break

        rounds_summary.append(
            {
                "round": round_index + 1,
                "status": "ok",
                "accepted_corners": accepted,
                "rejected_corners": rejected,
                "pose_failures": pose_failures,
                "corner_truth_rms_px": rms(round_truth_errors),
                "corner_truth_p95_px": percentile(round_truth_errors, 95),
                "saddle_center_std_median_px": percentile(center_std_values, 50),
                "saddle_center_std_p95_px": percentile(center_std_values, 95),
                "saddle_cost_ratio_median": percentile(cost_ratios, 50),
                "opencv_rms_px": float(final_calibration[0]),
            }
        )
        working_corners = refined_corners

    final_truth_errors: list[float] = []
    for corners, ids, truth_pose in zip(working_corners, charuco_ids, truth_poses):
        errors = charuco_truth_errors(
            board,
            corners,
            ids,
            truth_pose["rvec"],
            truth_pose["tvec"],
            truth_camera_matrix,
            truth_dist_coeffs,
        )
        final_truth_errors.extend(float(value) for value in errors)

    output: dict[str, Any] = {
        "algorithm": "closed_loop_saddle_photometric_refinement",
        "model": "I = a + b * tanh(u/sigma) * tanh(v/sigma), local LM, pose/calibration closed loop",
        "rounds": rounds_summary,
        "corner_truth_rms_px": rms(final_truth_errors),
        "corner_truth_p95_px": percentile(final_truth_errors, 95),
        "corner_truth_max_px": max(final_truth_errors) if final_truth_errors else None,
    }
    if final_calibration is not None:
        output["calibration"] = summarize_calibration(
            calibration=final_calibration,
            truth_camera_matrix=truth_camera_matrix,
            truth_dist_coeffs=truth_dist_coeffs,
            board=board,
            charuco_corners=working_corners,
            charuco_ids=charuco_ids,
        )
    else:
        output["calibration"] = {"status": "blocked"}
    return output


def run_target_refinement(
    board: cv2.aruco.CharucoBoard,
    board_config: BoardConfig,
    texture: np.ndarray,
    images: list[np.ndarray],
    initial_corners: list[np.ndarray],
    charuco_ids: list[np.ndarray],
    truth_poses: list[dict[str, np.ndarray]],
    truth_camera_matrix: np.ndarray,
    truth_dist_coeffs: np.ndarray,
    initial_camera_matrix: list[list[float]],
    initial_dist_coeffs: list[float],
    image_size: tuple[int, int],
    patch_radius: int,
    max_iterations: int,
    rounds: int,
    calibration_model: str,
) -> dict[str, Any]:
    working_corners = [corners.copy().astype(np.float32) for corners in initial_corners]
    working_k = np.asarray(initial_camera_matrix, dtype=np.float64)
    working_dist = np.asarray(initial_dist_coeffs, dtype=np.float64).reshape(-1, 1)
    texture_float = texture.astype(np.float64) / 255.0
    rounds_summary: list[dict[str, Any]] = []
    final_calibration: tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]] | None = None

    for round_index in range(rounds):
        refined_corners: list[np.ndarray] = []
        round_truth_errors: list[float] = []
        accepted = 0
        rejected = 0
        pose_failures = 0
        center_std_values: list[float] = []
        cost_ratios: list[float] = []

        for image, corners, ids, truth_pose in zip(images, working_corners, charuco_ids, truth_poses):
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float64) / 255.0
            object_points = object_points_for_ids(board, ids)
            image_points = corners.reshape(-1, 2).astype(np.float64)
            pose = estimate_view_pose(object_points, image_points, working_k, working_dist)
            if pose is None:
                pose_failures += 1
                refined_corners.append(corners)
                errors = charuco_truth_errors(
                    board,
                    corners,
                    ids,
                    truth_pose["rvec"],
                    truth_pose["tvec"],
                    truth_camera_matrix,
                    truth_dist_coeffs,
                )
                round_truth_errors.extend(float(value) for value in errors)
                continue

            rvec, tvec = pose
            view_refined = corners.copy().astype(np.float32)
            for corner_index, (corner, marker_id) in enumerate(zip(corners.reshape(-1, 2), ids.reshape(-1))):
                vectors = project_local_corner_vectors(
                    board=board,
                    board_config=board_config,
                    marker_id=int(marker_id),
                    rvec=rvec,
                    tvec=tvec,
                    camera_matrix=working_k,
                    dist_coeffs=working_dist,
                )
                if vectors is None:
                    rejected += 1
                    continue
                fit = refine_target_corner(
                    gray=gray,
                    texture=texture_float,
                    board_config=board_config,
                    marker_id=int(marker_id),
                    initial_xy=corner.astype(np.float64),
                    axis_x=vectors[0],
                    axis_y=vectors[1],
                    patch_radius=patch_radius,
                    max_iterations=max_iterations,
                )
                if fit["status"] != "ok":
                    rejected += 1
                    continue
                displacement = float(np.linalg.norm(np.asarray(fit["xy"]) - corner))
                if displacement > max(3.0, patch_radius * 0.55):
                    rejected += 1
                    continue
                view_refined[corner_index, 0, 0] = float(fit["xy"][0])
                view_refined[corner_index, 0, 1] = float(fit["xy"][1])
                accepted += 1
                if fit["center_std_px"] is not None:
                    center_std_values.append(float(fit["center_std_px"]))
                if fit["cost_before"] > 0:
                    cost_ratios.append(float(fit["cost_after"] / fit["cost_before"]))

            refined_corners.append(view_refined)
            errors = charuco_truth_errors(
                board,
                view_refined,
                ids,
                truth_pose["rvec"],
                truth_pose["tvec"],
                truth_camera_matrix,
                truth_dist_coeffs,
            )
            round_truth_errors.extend(float(value) for value in errors)

        try:
            final_calibration = calibrate_charuco(
                board=board,
                charuco_corners=refined_corners,
                charuco_ids=charuco_ids,
                image_size=image_size,
                camera_matrix_guess=working_k,
                dist_coeffs_guess=working_dist,
                model=calibration_model,
            )
            working_k = final_calibration[1].copy()
            working_dist = final_calibration[2].copy()
        except cv2.error as exc:
            rounds_summary.append(
                {
                    "round": round_index + 1,
                    "status": "blocked",
                    "reason": str(exc).splitlines()[0],
                    "accepted_corners": accepted,
                    "rejected_corners": rejected,
                    "pose_failures": pose_failures,
                    "corner_truth_rms_px": rms(round_truth_errors),
                    "corner_truth_p95_px": percentile(round_truth_errors, 95),
                }
            )
            working_corners = refined_corners
            break

        rounds_summary.append(
            {
                "round": round_index + 1,
                "status": "ok",
                "accepted_corners": accepted,
                "rejected_corners": rejected,
                "pose_failures": pose_failures,
                "corner_truth_rms_px": rms(round_truth_errors),
                "corner_truth_p95_px": percentile(round_truth_errors, 95),
                "target_center_std_median_px": percentile(center_std_values, 50),
                "target_center_std_p95_px": percentile(center_std_values, 95),
                "target_cost_ratio_median": percentile(cost_ratios, 50),
                "opencv_rms_px": float(final_calibration[0]),
            }
        )
        working_corners = refined_corners

    final_truth_errors: list[float] = []
    for corners, ids, truth_pose in zip(working_corners, charuco_ids, truth_poses):
        errors = charuco_truth_errors(
            board,
            corners,
            ids,
            truth_pose["rvec"],
            truth_pose["tvec"],
            truth_camera_matrix,
            truth_dist_coeffs,
        )
        final_truth_errors.extend(float(value) for value in errors)

    output: dict[str, Any] = {
        "algorithm": "closed_loop_target_texture_refinement",
        "model": "known target texture patch + local projective axes + fitted blur/affine intensity, pose/calibration closed loop",
        "rounds": rounds_summary,
        "corner_truth_rms_px": rms(final_truth_errors),
        "corner_truth_p95_px": percentile(final_truth_errors, 95),
        "corner_truth_max_px": max(final_truth_errors) if final_truth_errors else None,
    }
    if final_calibration is not None:
        output["calibration"] = summarize_calibration(
            calibration=final_calibration,
            truth_camera_matrix=truth_camera_matrix,
            truth_dist_coeffs=truth_dist_coeffs,
            board=board,
            charuco_corners=working_corners,
            charuco_ids=charuco_ids,
        )
    else:
        output["calibration"] = {"status": "blocked"}
    return output


def run_oracle_projection_calibration(
    board: cv2.aruco.CharucoBoard,
    charuco_ids: list[np.ndarray],
    truth_poses: list[dict[str, np.ndarray]],
    truth_camera_matrix: np.ndarray,
    truth_dist_coeffs: np.ndarray,
    image_size: tuple[int, int],
    calibration_model: str,
) -> dict[str, Any]:
    oracle_corners: list[np.ndarray] = []
    oracle_truth_errors: list[float] = []
    chessboard_corners = board.getChessboardCorners()
    for ids, pose in zip(charuco_ids, truth_poses):
        object_points = np.asarray([chessboard_corners[int(marker_id)] for marker_id in ids.reshape(-1)], dtype=np.float64)
        projected, _ = cv2.projectPoints(
            object_points,
            pose["rvec"],
            pose["tvec"],
            truth_camera_matrix,
            truth_dist_coeffs,
        )
        corners = projected.reshape(-1, 1, 2).astype(np.float32)
        oracle_corners.append(corners)
        errors = charuco_truth_errors(
            board,
            corners,
            ids,
            pose["rvec"],
            pose["tvec"],
            truth_camera_matrix,
            truth_dist_coeffs,
        )
        oracle_truth_errors.extend(float(value) for value in errors)

    try:
        calibration = calibrate_charuco(
            board=board,
            charuco_corners=oracle_corners,
            charuco_ids=charuco_ids,
            image_size=image_size,
            camera_matrix_guess=truth_camera_matrix,
            dist_coeffs_guess=truth_dist_coeffs,
            model=calibration_model,
        )
        summary = summarize_calibration(
            calibration=calibration,
            truth_camera_matrix=truth_camera_matrix,
            truth_dist_coeffs=truth_dist_coeffs,
            board=board,
            charuco_corners=oracle_corners,
            charuco_ids=charuco_ids,
        )
    except cv2.error as exc:
        summary = {
            "status": "blocked",
            "reason": str(exc).splitlines()[0],
        }
    return {
        "algorithm": "truth_projection_numerical_floor",
        "meaning": "This is not a detector; it shows the calibration optimizer/geometric coverage floor if image measurements were exact.",
        "corner_truth_rms_px": rms(oracle_truth_errors),
        "corner_truth_p95_px": percentile(oracle_truth_errors, 95),
        "calibration": summary,
    }


def object_points_for_ids(board: cv2.aruco.CharucoBoard, ids: np.ndarray) -> np.ndarray:
    chessboard_corners = board.getChessboardCorners()
    return np.asarray([chessboard_corners[int(marker_id)] for marker_id in ids.reshape(-1)], dtype=np.float64)


def estimate_view_pose(
    object_points: np.ndarray,
    image_points: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> tuple[np.ndarray, np.ndarray] | None:
    if len(object_points) < 6:
        return None
    ok, rvec, tvec = cv2.solvePnP(
        object_points.astype(np.float64),
        image_points.astype(np.float64),
        camera_matrix,
        dist_coeffs,
        flags=cv2.SOLVEPNP_ITERATIVE,
    )
    if not ok:
        return None
    refine_lm = getattr(cv2, "solvePnPRefineLM", None)
    if refine_lm is not None:
        rvec, tvec = refine_lm(
            object_points.astype(np.float64),
            image_points.astype(np.float64),
            camera_matrix,
            dist_coeffs,
            rvec,
            tvec,
        )
    return rvec, tvec


def project_local_corner_basis(
    board: cv2.aruco.CharucoBoard,
    board_config: BoardConfig,
    marker_id: int,
    rvec: np.ndarray,
    tvec: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> tuple[np.ndarray, np.ndarray] | None:
    vectors = project_local_corner_vectors(
        board=board,
        board_config=board_config,
        marker_id=marker_id,
        rvec=rvec,
        tvec=tvec,
        camera_matrix=camera_matrix,
        dist_coeffs=dist_coeffs,
    )
    if vectors is None:
        return None
    axis_x, axis_y = vectors
    axis_x = axis_x / np.linalg.norm(axis_x)
    axis_y = axis_y / np.linalg.norm(axis_y)
    determinant = axis_x[0] * axis_y[1] - axis_x[1] * axis_y[0]
    if abs(determinant) < 0.2:
        return None
    return axis_x.astype(np.float64), axis_y.astype(np.float64)


def project_local_corner_vectors(
    board: cv2.aruco.CharucoBoard,
    board_config: BoardConfig,
    marker_id: int,
    rvec: np.ndarray,
    tvec: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> tuple[np.ndarray, np.ndarray] | None:
    grid_w = board_config.squares_x - 1
    grid_h = board_config.squares_y - 1
    col = marker_id % grid_w
    row = marker_id // grid_w
    if row < 0 or row >= grid_h:
        return None
    chessboard_corners = board.getChessboardCorners()
    if col < grid_w - 1:
        x_id = marker_id + 1
        x_reverse = False
    elif col > 0:
        x_id = marker_id - 1
        x_reverse = True
    else:
        return None
    if row < grid_h - 1:
        y_id = marker_id + grid_w
        y_reverse = False
    elif row > 0:
        y_id = marker_id - grid_w
        y_reverse = True
    else:
        return None
    points = np.asarray(
        [
            chessboard_corners[marker_id],
            chessboard_corners[x_id],
            chessboard_corners[y_id],
        ],
        dtype=np.float64,
    )
    projected, _ = cv2.projectPoints(points, rvec, tvec, camera_matrix, dist_coeffs)
    projected = projected.reshape(-1, 2)
    axis_x = projected[0] - projected[1] if x_reverse else projected[1] - projected[0]
    axis_y = projected[0] - projected[2] if y_reverse else projected[2] - projected[0]
    if np.linalg.norm(axis_x) < 2.0 or np.linalg.norm(axis_y) < 2.0:
        return None
    determinant = axis_x[0] * axis_y[1] - axis_x[1] * axis_y[0]
    if abs(determinant) < 4.0:
        return None
    return axis_x.astype(np.float64), axis_y.astype(np.float64)


def refine_saddle_corner(
    gray: np.ndarray,
    initial_xy: np.ndarray,
    axis_x: np.ndarray,
    axis_y: np.ndarray,
    patch_radius: int,
    max_iterations: int,
) -> dict[str, Any]:
    height, width = gray.shape
    x0, y0 = float(initial_xy[0]), float(initial_xy[1])
    min_x = int(math.floor(x0)) - patch_radius
    max_x = int(math.floor(x0)) + patch_radius + 1
    min_y = int(math.floor(y0)) - patch_radius
    max_y = int(math.floor(y0)) + patch_radius + 1
    if min_x < 1 or min_y < 1 or max_x >= width - 1 or max_y >= height - 1:
        return {"status": "out_of_bounds"}

    yy, xx = np.mgrid[min_y:max_y, min_x:max_x]
    samples = gray[min_y:max_y, min_x:max_x].reshape(-1)
    xs = xx.reshape(-1).astype(np.float64)
    ys = yy.reshape(-1).astype(np.float64)
    p = np.array([x0, y0, math.log(1.15)], dtype=np.float64)
    initial_residual, initial_coef = saddle_residual(p, xs, ys, samples, axis_x, axis_y)
    best_cost = float(np.mean(initial_residual * initial_residual))
    lam = 1e-3
    status = "ok"

    for _ in range(max_iterations):
        residual, _ = saddle_residual(p, xs, ys, samples, axis_x, axis_y)
        jacobian = finite_difference_saddle_jacobian(p, xs, ys, samples, axis_x, axis_y)
        jtj = jacobian.T @ jacobian
        gradient = jacobian.T @ residual
        damping = lam * np.diag(np.maximum(np.diag(jtj), 1e-9))
        try:
            step = np.linalg.solve(jtj + damping, -gradient)
        except np.linalg.LinAlgError:
            status = "singular"
            break
        if not np.all(np.isfinite(step)):
            status = "nonfinite_step"
            break
        if abs(step[0]) > patch_radius or abs(step[1]) > patch_radius or abs(step[2]) > 1.5:
            step = np.clip(step, [-patch_radius, -patch_radius, -1.5], [patch_radius, patch_radius, 1.5])
        candidate = p + step
        candidate[2] = float(np.clip(candidate[2], math.log(0.35), math.log(max(5.0, patch_radius))))
        candidate_residual, _ = saddle_residual(candidate, xs, ys, samples, axis_x, axis_y)
        candidate_cost = float(np.mean(candidate_residual * candidate_residual))
        if candidate_cost < best_cost:
            p = candidate
            best_cost = candidate_cost
            lam = max(lam * 0.25, 1e-9)
            if float(np.linalg.norm(step[:2])) < 1e-5 and abs(float(step[2])) < 1e-5:
                break
        else:
            lam = min(lam * 8.0, 1e9)

    final_residual, final_coef = saddle_residual(p, xs, ys, samples, axis_x, axis_y)
    final_cost = float(np.mean(final_residual * final_residual))
    contrast = float(final_coef[1])
    if abs(contrast) < 0.015:
        return {
            "status": "low_contrast",
            "cost_before": float(np.mean(initial_residual * initial_residual)),
            "cost_after": final_cost,
        }
    if final_cost >= float(np.mean(initial_residual * initial_residual)):
        return {
            "status": "no_improvement",
            "cost_before": float(np.mean(initial_residual * initial_residual)),
            "cost_after": final_cost,
        }

    center_std_px = saddle_center_uncertainty(p, xs, ys, samples, axis_x, axis_y, final_residual)
    return {
        "status": status,
        "xy": [float(p[0]), float(p[1])],
        "sigma_px": float(math.exp(p[2])),
        "offset": float(final_coef[0]),
        "contrast": contrast,
        "cost_before": float(np.mean(initial_residual * initial_residual)),
        "cost_after": final_cost,
        "center_std_px": center_std_px,
    }


def saddle_residual(
    p: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    samples: np.ndarray,
    axis_x: np.ndarray,
    axis_y: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    q = saddle_basis(p, xs, ys, axis_x, axis_y)
    design = np.column_stack([np.ones_like(q), q])
    coef, *_ = np.linalg.lstsq(design, samples, rcond=None)
    residual = design @ coef - samples
    return residual, coef


def saddle_basis(
    p: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    axis_x: np.ndarray,
    axis_y: np.ndarray,
) -> np.ndarray:
    rel_x = xs - p[0]
    rel_y = ys - p[1]
    matrix = np.array(
        [
            [axis_x[0], axis_y[0]],
            [axis_x[1], axis_y[1]],
        ],
        dtype=np.float64,
    )
    inv_matrix = np.linalg.inv(matrix)
    u = inv_matrix[0, 0] * rel_x + inv_matrix[0, 1] * rel_y
    v = inv_matrix[1, 0] * rel_x + inv_matrix[1, 1] * rel_y
    sigma = math.exp(float(p[2]))
    return np.tanh(u / sigma) * np.tanh(v / sigma)


def finite_difference_saddle_jacobian(
    p: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    samples: np.ndarray,
    axis_x: np.ndarray,
    axis_y: np.ndarray,
) -> np.ndarray:
    eps = np.array([1e-3, 1e-3, 1e-3], dtype=np.float64)
    columns = []
    for index, step_size in enumerate(eps):
        step = np.zeros_like(p)
        step[index] = step_size
        plus, _ = saddle_residual(p + step, xs, ys, samples, axis_x, axis_y)
        minus, _ = saddle_residual(p - step, xs, ys, samples, axis_x, axis_y)
        columns.append((plus - minus) / (2.0 * step_size))
    return np.column_stack(columns)


def saddle_center_uncertainty(
    p: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    samples: np.ndarray,
    axis_x: np.ndarray,
    axis_y: np.ndarray,
    residual: np.ndarray,
) -> float | None:
    jacobian = finite_difference_saddle_jacobian(p, xs, ys, samples, axis_x, axis_y)
    dof = max(1, len(residual) - jacobian.shape[1])
    sigma2 = float((residual @ residual) / dof)
    try:
        covariance = sigma2 * np.linalg.inv(jacobian.T @ jacobian)
    except np.linalg.LinAlgError:
        return None
    if not np.all(np.isfinite(covariance)):
        return None
    return float(np.sqrt(max(0.0, 0.5 * (covariance[0, 0] + covariance[1, 1]))))


def refine_target_corner(
    gray: np.ndarray,
    texture: np.ndarray,
    board_config: BoardConfig,
    marker_id: int,
    initial_xy: np.ndarray,
    axis_x: np.ndarray,
    axis_y: np.ndarray,
    patch_radius: int,
    max_iterations: int,
) -> dict[str, Any]:
    height, width = gray.shape
    x0, y0 = float(initial_xy[0]), float(initial_xy[1])
    min_x = int(math.floor(x0)) - patch_radius
    max_x = int(math.floor(x0)) + patch_radius + 1
    min_y = int(math.floor(y0)) - patch_radius
    max_y = int(math.floor(y0)) + patch_radius + 1
    if min_x < 1 or min_y < 1 or max_x >= width - 1 or max_y >= height - 1:
        return {"status": "out_of_bounds"}

    yy, xx = np.mgrid[min_y:max_y, min_x:max_x]
    patch_shape = yy.shape
    samples = gray[min_y:max_y, min_x:max_x].reshape(-1)
    xs = xx.reshape(-1).astype(np.float64)
    ys = yy.reshape(-1).astype(np.float64)
    p = np.array([x0, y0, math.log(1.1)], dtype=np.float64)
    initial_residual, initial_coef = target_residual(
        p,
        xs,
        ys,
        samples,
        texture,
        board_config,
        marker_id,
        axis_x,
        axis_y,
        patch_shape,
    )
    best_cost = float(np.mean(initial_residual * initial_residual))
    lam = 1e-3
    status = "ok"

    for _ in range(max_iterations):
        residual, _ = target_residual(
            p,
            xs,
            ys,
            samples,
            texture,
            board_config,
            marker_id,
            axis_x,
            axis_y,
            patch_shape,
        )
        jacobian = finite_difference_target_jacobian(
            p,
            xs,
            ys,
            samples,
            texture,
            board_config,
            marker_id,
            axis_x,
            axis_y,
            patch_shape,
        )
        jtj = jacobian.T @ jacobian
        gradient = jacobian.T @ residual
        damping = lam * np.diag(np.maximum(np.diag(jtj), 1e-9))
        try:
            step = np.linalg.solve(jtj + damping, -gradient)
        except np.linalg.LinAlgError:
            status = "singular"
            break
        if not np.all(np.isfinite(step)):
            status = "nonfinite_step"
            break
        if abs(step[0]) > patch_radius or abs(step[1]) > patch_radius or abs(step[2]) > 1.5:
            step = np.clip(step, [-patch_radius, -patch_radius, -1.5], [patch_radius, patch_radius, 1.5])
        candidate = p + step
        candidate[2] = float(np.clip(candidate[2], math.log(0.25), math.log(max(5.0, patch_radius))))
        candidate_residual, _ = target_residual(
            candidate,
            xs,
            ys,
            samples,
            texture,
            board_config,
            marker_id,
            axis_x,
            axis_y,
            patch_shape,
        )
        candidate_cost = float(np.mean(candidate_residual * candidate_residual))
        if candidate_cost < best_cost:
            p = candidate
            best_cost = candidate_cost
            lam = max(lam * 0.25, 1e-9)
            if float(np.linalg.norm(step[:2])) < 1e-5 and abs(float(step[2])) < 1e-5:
                break
        else:
            lam = min(lam * 8.0, 1e9)

    final_residual, final_coef = target_residual(
        p,
        xs,
        ys,
        samples,
        texture,
        board_config,
        marker_id,
        axis_x,
        axis_y,
        patch_shape,
    )
    initial_cost = float(np.mean(initial_residual * initial_residual))
    final_cost = float(np.mean(final_residual * final_residual))
    contrast = float(final_coef[1])
    if abs(contrast) < 0.015:
        return {"status": "low_contrast", "cost_before": initial_cost, "cost_after": final_cost}
    if final_cost >= initial_cost:
        return {"status": "no_improvement", "cost_before": initial_cost, "cost_after": final_cost}
    center_std_px = target_center_uncertainty(
        p,
        xs,
        ys,
        samples,
        texture,
        board_config,
        marker_id,
        axis_x,
        axis_y,
        patch_shape,
        final_residual,
    )
    return {
        "status": status,
        "xy": [float(p[0]), float(p[1])],
        "sigma_px": float(math.exp(p[2])),
        "offset": float(final_coef[0]),
        "contrast": contrast,
        "cost_before": initial_cost,
        "cost_after": final_cost,
        "center_std_px": center_std_px,
    }


def target_residual(
    p: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    samples: np.ndarray,
    texture: np.ndarray,
    board_config: BoardConfig,
    marker_id: int,
    axis_x: np.ndarray,
    axis_y: np.ndarray,
    patch_shape: tuple[int, int],
) -> tuple[np.ndarray, np.ndarray]:
    q = target_template_basis(
        p,
        xs,
        ys,
        texture,
        board_config,
        marker_id,
        axis_x,
        axis_y,
        patch_shape,
    )
    design = np.column_stack([np.ones_like(q), q])
    coef, *_ = np.linalg.lstsq(design, samples, rcond=None)
    residual = design @ coef - samples
    return residual, coef


def target_template_basis(
    p: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    texture: np.ndarray,
    board_config: BoardConfig,
    marker_id: int,
    axis_x: np.ndarray,
    axis_y: np.ndarray,
    patch_shape: tuple[int, int],
) -> np.ndarray:
    grid_w = board_config.squares_x - 1
    col = marker_id % grid_w
    row = marker_id // grid_w
    rel_x = xs - p[0]
    rel_y = ys - p[1]
    matrix = np.array(
        [
            [axis_x[0], axis_y[0]],
            [axis_x[1], axis_y[1]],
        ],
        dtype=np.float64,
    )
    inv_matrix = np.linalg.inv(matrix)
    u_square = inv_matrix[0, 0] * rel_x + inv_matrix[0, 1] * rel_y
    v_square = inv_matrix[1, 0] * rel_x + inv_matrix[1, 1] * rel_y
    board_x_m = (col + 1.0 + u_square) * board_config.square_length_m
    board_y_m = (row + 1.0 + v_square) * board_config.square_length_m
    tex_h, tex_w = texture.shape[:2]
    board_w_m = board_config.squares_x * board_config.square_length_m
    board_h_m = board_config.squares_y * board_config.square_length_m
    tex_x = board_x_m / board_w_m * (tex_w - 1)
    tex_y = board_y_m / board_h_m * (tex_h - 1)
    sampled = bilinear_sample(texture, tex_x, tex_y).reshape(patch_shape)
    sigma = math.exp(float(p[2]))
    if sigma > 0.3:
        sampled = cv2.GaussianBlur(sampled, (0, 0), sigma)
    return sampled.reshape(-1)


def bilinear_sample(image: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    xs = np.clip(xs, 0.0, width - 1.001)
    ys = np.clip(ys, 0.0, height - 1.001)
    x0 = np.floor(xs).astype(np.int32)
    y0 = np.floor(ys).astype(np.int32)
    x1 = np.clip(x0 + 1, 0, width - 1)
    y1 = np.clip(y0 + 1, 0, height - 1)
    wx = xs - x0
    wy = ys - y0
    top = image[y0, x0] * (1.0 - wx) + image[y0, x1] * wx
    bottom = image[y1, x0] * (1.0 - wx) + image[y1, x1] * wx
    return top * (1.0 - wy) + bottom * wy


def finite_difference_target_jacobian(
    p: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    samples: np.ndarray,
    texture: np.ndarray,
    board_config: BoardConfig,
    marker_id: int,
    axis_x: np.ndarray,
    axis_y: np.ndarray,
    patch_shape: tuple[int, int],
) -> np.ndarray:
    eps = np.array([1e-3, 1e-3, 1e-3], dtype=np.float64)
    columns = []
    for index, step_size in enumerate(eps):
        step = np.zeros_like(p)
        step[index] = step_size
        plus, _ = target_residual(
            p + step,
            xs,
            ys,
            samples,
            texture,
            board_config,
            marker_id,
            axis_x,
            axis_y,
            patch_shape,
        )
        minus, _ = target_residual(
            p - step,
            xs,
            ys,
            samples,
            texture,
            board_config,
            marker_id,
            axis_x,
            axis_y,
            patch_shape,
        )
        columns.append((plus - minus) / (2.0 * step_size))
    return np.column_stack(columns)


def target_center_uncertainty(
    p: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    samples: np.ndarray,
    texture: np.ndarray,
    board_config: BoardConfig,
    marker_id: int,
    axis_x: np.ndarray,
    axis_y: np.ndarray,
    patch_shape: tuple[int, int],
    residual: np.ndarray,
) -> float | None:
    jacobian = finite_difference_target_jacobian(
        p,
        xs,
        ys,
        samples,
        texture,
        board_config,
        marker_id,
        axis_x,
        axis_y,
        patch_shape,
    )
    dof = max(1, len(residual) - jacobian.shape[1])
    sigma2 = float((residual @ residual) / dof)
    try:
        covariance = sigma2 * np.linalg.inv(jacobian.T @ jacobian)
    except np.linalg.LinAlgError:
        return None
    if not np.all(np.isfinite(covariance)):
        return None
    return float(np.sqrt(max(0.0, 0.5 * (covariance[0, 0] + covariance[1, 1]))))


def calibrate_charuco(
    board: cv2.aruco.CharucoBoard,
    charuco_corners: list[np.ndarray],
    charuco_ids: list[np.ndarray],
    image_size: tuple[int, int],
    camera_matrix_guess: np.ndarray | None,
    dist_coeffs_guess: np.ndarray | None = None,
    model: str = "standard5",
) -> tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]]:
    flags = 0
    dist_guess = normalize_dist_coeffs_guess(dist_coeffs_guess, model)
    if model == "rational8":
        flags |= cv2.CALIB_RATIONAL_MODEL
    if camera_matrix_guess is not None:
        flags |= cv2.CALIB_USE_INTRINSIC_GUESS
        camera_matrix_guess = camera_matrix_guess.copy()
        if dist_guess is None:
            dist_guess = np.zeros((8 if model == "rational8" else 5, 1), dtype=np.float64)

    return cv2.aruco.calibrateCameraCharuco(
        charucoCorners=charuco_corners,
        charucoIds=charuco_ids,
        board=board,
        imageSize=image_size,
        cameraMatrix=camera_matrix_guess,
        distCoeffs=dist_guess,
        flags=flags,
        criteria=CALIBRATION_CRITERIA,
    )


def normalize_dist_coeffs_guess(dist_coeffs_guess: np.ndarray | None, model: str) -> np.ndarray | None:
    if dist_coeffs_guess is None:
        if model == "rational8":
            return np.zeros((8, 1), dtype=np.float64)
        return None
    needed = 8 if model == "rational8" else 5
    flat = np.asarray(dist_coeffs_guess, dtype=np.float64).reshape(-1)
    normalized = np.zeros((needed, 1), dtype=np.float64)
    count = min(needed, len(flat))
    normalized[:count, 0] = flat[:count]
    return normalized


def summarize_calibration(
    calibration: tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]],
    truth_camera_matrix: np.ndarray,
    truth_dist_coeffs: np.ndarray,
    board: cv2.aruco.CharucoBoard,
    charuco_corners: list[np.ndarray],
    charuco_ids: list[np.ndarray],
) -> dict[str, Any]:
    rms_error, camera_matrix, dist_coeffs, rvecs, tvecs = calibration
    reproj_errors = compute_reprojection_errors(
        board,
        charuco_corners,
        charuco_ids,
        camera_matrix,
        dist_coeffs,
        rvecs,
        tvecs,
    )
    dist_flat = dist_coeffs.reshape(-1)
    truth_dist = np.zeros_like(dist_flat)
    common = min(len(dist_flat), len(truth_dist_coeffs))
    truth_dist[:common] = truth_dist_coeffs[:common]
    return {
        "status": "ok",
        "opencv_rms_px": float(rms_error),
        "computed_reprojection_rms_px": rms(reproj_errors),
        "computed_reprojection_p95_px": percentile(reproj_errors, 95),
        "camera_matrix": camera_matrix.tolist(),
        "dist_coeffs": dist_flat.tolist(),
        "intrinsic_error": {
            "fx_px": float(camera_matrix[0, 0] - truth_camera_matrix[0, 0]),
            "fy_px": float(camera_matrix[1, 1] - truth_camera_matrix[1, 1]),
            "cx_px": float(camera_matrix[0, 2] - truth_camera_matrix[0, 2]),
            "cy_px": float(camera_matrix[1, 2] - truth_camera_matrix[1, 2]),
            "fx_rel": safe_div(camera_matrix[0, 0] - truth_camera_matrix[0, 0], truth_camera_matrix[0, 0]),
            "fy_rel": safe_div(camera_matrix[1, 1] - truth_camera_matrix[1, 1], truth_camera_matrix[1, 1]),
        },
        "distortion_error_l2": float(np.linalg.norm(dist_flat - truth_dist)),
        "view_reprojection_rms_px": reproj_errors,
    }


def compute_reprojection_errors(
    board: cv2.aruco.CharucoBoard,
    charuco_corners: list[np.ndarray],
    charuco_ids: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: tuple[np.ndarray, ...],
    tvecs: tuple[np.ndarray, ...],
) -> list[float]:
    chessboard_corners = board.getChessboardCorners()
    errors: list[float] = []
    for corners, ids, rvec, tvec in zip(charuco_corners, charuco_ids, rvecs, tvecs):
        ids_flat = ids.reshape(-1)
        object_points = np.asarray([chessboard_corners[int(marker_id)] for marker_id in ids_flat], dtype=np.float32)
        image_points = corners.reshape(-1, 2).astype(np.float32)
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        diff = projected.reshape(-1, 2) - image_points
        errors.append(float(np.sqrt(np.mean(np.sum(diff * diff, axis=1)))))
    return errors


def classify_bottleneck(result: dict[str, Any]) -> str:
    detection = result["detection"]
    calibration = result.get("calibration", {})
    if detection["valid_views"] < result["run_config"]["min_valid_views"]:
        return "detection coverage: too few usable ChArUco views"
    corner_rms = detection.get("corner_truth_rms_px")
    if corner_rms is not None and corner_rms > 0.05:
        return "corner localization: blur/noise/ISP bias dominates before calibration"
    if calibration.get("status") != "ok":
        return "calibration blocked"
    intrinsic = calibration["intrinsic_error"]
    if abs(intrinsic["fx_rel"]) > 0.002 or abs(intrinsic["fy_rel"]) > 0.002:
        return "pose coverage/model mismatch: focal length drift exceeds 0.2%"
    if calibration["opencv_rms_px"] > 0.05:
        return "model residual: reprojection RMS remains above 0.05 px"
    return "numeric/model fit: no dominant bottleneck in this synthetic condition"


def write_single_run_summary(path: Path, result: dict[str, Any]) -> None:
    calibration = result.get("calibration", {})
    lines = [
        "# Calibration Precision Rehearsal Result",
        "",
        f"- condition: `{result['condition_name']}`",
        f"- valid views: {result['detection']['valid_views']}/{result['detection']['requested_views']}",
        f"- corner truth RMS: {format_optional(result['detection']['corner_truth_rms_px'])} px",
        f"- corner truth p95: {format_optional(result['detection']['corner_truth_p95_px'])} px",
        f"- bottleneck: {result['bottleneck']}",
    ]
    if calibration.get("status") == "ok":
        intrinsic = calibration["intrinsic_error"]
        lines.extend(
            [
                f"- OpenCV RMS: {calibration['opencv_rms_px']:.6f} px",
                f"- computed reprojection RMS: {calibration['computed_reprojection_rms_px']:.6f} px",
                f"- fx error: {intrinsic['fx_px']:.4f} px ({intrinsic['fx_rel']:.6%})",
                f"- fy error: {intrinsic['fy_px']:.4f} px ({intrinsic['fy_rel']:.6%})",
                f"- cx/cy error: {intrinsic['cx_px']:.4f} px, {intrinsic['cy_px']:.4f} px",
            ]
        )
    else:
        lines.append(f"- calibration: {calibration.get('reason', 'blocked')}")
    refinement = result.get("model_refinement")
    if refinement:
        refined_calibration = refinement.get("calibration", {})
        lines.extend(
            [
                "",
                "## Model refinement",
                "",
                f"- algorithm: `{refinement['algorithm']}`",
                f"- refined corner truth RMS: {format_optional(refinement.get('corner_truth_rms_px'))} px",
                f"- refined corner truth p95: {format_optional(refinement.get('corner_truth_p95_px'))} px",
            ]
        )
        if refined_calibration.get("status") == "ok":
            refined_intrinsic = refined_calibration["intrinsic_error"]
            lines.extend(
                [
                    f"- refined OpenCV RMS: {refined_calibration['opencv_rms_px']:.6f} px",
                    f"- refined fx error: {refined_intrinsic['fx_px']:.4f} px ({refined_intrinsic['fx_rel']:.6%})",
                    f"- refined fy error: {refined_intrinsic['fy_px']:.4f} px ({refined_intrinsic['fy_rel']:.6%})",
                ]
            )
    oracle = result.get("oracle_floor")
    if oracle:
        oracle_calibration = oracle.get("calibration", {})
        lines.extend(
            [
                "",
                "## Oracle floor",
                "",
                f"- oracle corner truth RMS: {format_optional(oracle.get('corner_truth_rms_px'))} px",
            ]
        )
        if oracle_calibration.get("status") == "ok":
            oracle_intrinsic = oracle_calibration["intrinsic_error"]
            lines.extend(
                [
                    f"- oracle OpenCV RMS: {oracle_calibration['opencv_rms_px']:.9f} px",
                    f"- oracle fx error: {oracle_intrinsic['fx_px']:.8f} px ({oracle_intrinsic['fx_rel']:.9%})",
                    f"- oracle fy error: {oracle_intrinsic['fy_px']:.8f} px ({oracle_intrinsic['fy_rel']:.9%})",
                ]
            )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_sensitivity_summary(path: Path, results: list[dict[str, Any]]) -> None:
    rows = []
    for result in results:
        calibration = result.get("calibration", {})
        intrinsic = calibration.get("intrinsic_error", {})
        refinement = result.get("model_refinement", {})
        refined_calibration = refinement.get("calibration", {})
        oracle = result.get("oracle_floor", {})
        oracle_calibration = oracle.get("calibration", {})
        rows.append(
            [
                result["condition_name"],
                f"{result['detection']['valid_views']}/{result['detection']['requested_views']}",
                format_optional(result["detection"]["corner_truth_rms_px"]),
                "blocked" if calibration.get("status") != "ok" else f"{calibration['opencv_rms_px']:.5f}",
                format_optional(refinement.get("corner_truth_rms_px")),
                "blocked" if refined_calibration.get("status") != "ok" else f"{refined_calibration['opencv_rms_px']:.5f}",
                "blocked" if oracle_calibration.get("status") != "ok" else f"{oracle_calibration['opencv_rms_px']:.8f}",
                "" if not intrinsic else f"{intrinsic['fx_rel']:.4%}",
                result["bottleneck"],
            ]
        )
    lines = [
        "# Calibration Sensitivity Summary",
        "",
        "| condition | valid views | corner RMS px | calib RMS px | refined corner RMS px | refined calib RMS px | oracle RMS px | fx rel err | bottleneck |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def rms(values: list[float] | np.ndarray) -> float | None:
    if len(values) == 0:
        return None
    array = np.asarray(values, dtype=np.float64)
    return float(np.sqrt(np.mean(array * array)))


def percentile(values: list[float] | np.ndarray, q: float) -> float | None:
    if len(values) == 0:
        return None
    return float(np.percentile(np.asarray(values, dtype=np.float64), q))


def safe_div(numerator: float, denominator: float) -> float | None:
    if denominator == 0:
        return None
    return float(numerator / denominator)


def format_optional(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.6f}"


if __name__ == "__main__":
    raise SystemExit(main())
