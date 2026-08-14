#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import itertools
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.imaging import ISPConfig, PSFConfig, apply_imaging_chain_to_gray
from tennisbotcv.calibration.math_utils import percentile, rms
from tennisbotcv.calibration.simulation import (
    camera_matrix_from_fov,
    count_inside,
    euler_to_rotation,
    is_pose_usable,
    make_camera_profile,
)


CALIBRATION_CRITERIA = (
    cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
    200,
    1e-12,
)


@dataclass(frozen=True)
class CircleGridConfig:
    cols: int
    rows: int
    spacing_m: float
    radius_m: float
    margin_m: float
    texture_pitch_px: int
    print_edge_blur_px: float


@dataclass(frozen=True)
class Scenario:
    blur_sigma_px: float
    read_noise_e: float
    gamma: float
    vignetting: float
    print_edge_blur_px: float


def main() -> int:
    return run_circle_grid_rehearsal(parse_args())


def run_circle_grid_rehearsal(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.stability_repeats > 0:
        results = run_stability(args, output_dir)
        (output_dir / "stability_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        write_stability_summary(output_dir / "summary.md", results)
    elif args.sensitivity == "none":
        result = run_once(args, output_dir)
        (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        write_summary(output_dir / "summary.md", result)
    else:
        results = []
        for index, scenario in enumerate(make_scenarios(args.sensitivity), start=1):
            print(
                f"[{index}] blur={scenario.blur_sigma_px}px noise={scenario.read_noise_e}e "
                f"gamma={scenario.gamma} vignette={scenario.vignetting} print_blur={scenario.print_edge_blur_px}px",
                flush=True,
            )
            scenario_args = argparse.Namespace(**vars(args))
            scenario_args.blur_sigma = scenario.blur_sigma_px
            scenario_args.read_noise = scenario.read_noise_e
            scenario_args.gamma = scenario.gamma
            scenario_args.vignetting = scenario.vignetting
            scenario_args.print_edge_blur_px = scenario.print_edge_blur_px
            scenario_args.no_images = True
            try:
                result = run_once(scenario_args, output_dir / f"scenario_{index:03d}")
            except RuntimeError as exc:
                result = {
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "status": "blocked",
                    "reason": str(exc),
                    "methods": {},
                    "detection": {"valid_views": 0, "requested_views": scenario_args.num_views},
                }
            result["scenario"] = asdict(scenario)
            results.append(result)
        (output_dir / "sensitivity_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        write_sensitivity_summary(output_dir / "summary.md", results)
    print(f"saved={output_dir}")
    return 0


@dataclass(frozen=True)
class CircleRenderCondition:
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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render circle-grid calibration images and compare OpenCV, ellipse, and Zernike-moment center refinement."
    )
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/circle_grid")
    parser.add_argument("--profile", choices=["wide", "tele"], default="wide")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--num-views", type=int, default=18)
    parser.add_argument("--min-views", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20260609)
    parser.add_argument("--cols", type=int, default=9)
    parser.add_argument("--rows", type=int, default=6)
    parser.add_argument("--spacing", type=float, default=0.042)
    parser.add_argument("--radius", type=float, default=0.012)
    parser.add_argument("--margin", type=float, default=0.035)
    parser.add_argument("--texture-pitch-px", type=int, default=110)
    parser.add_argument("--print-edge-blur-px", type=float, default=0.6)
    parser.add_argument("--blur-sigma", type=float, default=0.6)
    parser.add_argument("--motion-blur", type=int, default=0)
    parser.add_argument("--read-noise", type=float, default=1.5)
    parser.add_argument("--full-well", type=float, default=9000.0)
    parser.add_argument("--no-shot-noise", action="store_true")
    parser.add_argument("--bit-depth", type=int, default=10)
    parser.add_argument("--gamma", type=float, default=2.2)
    parser.add_argument("--exposure", type=float, default=0.9)
    parser.add_argument("--black-level", type=float, default=0.01)
    parser.add_argument("--vignetting", type=float, default=0.12)
    parser.add_argument("--background-gray", type=int, default=152)
    parser.add_argument("--jpeg-quality", type=int, default=0)
    parser.add_argument("--max-grid-homography-rms", type=float, default=1.2)
    parser.add_argument("--max-grid-homography-max", type=float, default=4.0)
    parser.add_argument("--no-images", action="store_true")
    parser.add_argument("--sensitivity", choices=["none", "fast"], default="none")
    parser.add_argument("--stability-repeats", type=int, default=0)
    parser.add_argument("--stability-progress-every", type=int, default=50)
    return parser.parse_args()


def run_stability(args: argparse.Namespace, output_dir: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    tmp_dir = output_dir / "_tmp"
    for repeat_index in range(args.stability_repeats):
        if args.stability_progress_every > 0 and (
            repeat_index == 0 or (repeat_index + 1) % args.stability_progress_every == 0
        ):
            print(f"[{repeat_index + 1}/{args.stability_repeats}] seed={args.seed + repeat_index}", flush=True)
        repeat_args = argparse.Namespace(**vars(args))
        repeat_args.seed = args.seed + repeat_index
        repeat_args.no_images = True
        repeat_args.sensitivity = "none"
        repeat_args.stability_repeats = 0
        try:
            result = run_once(repeat_args, tmp_dir)
        except RuntimeError as exc:
            result = {
                "created_at": datetime.now(timezone.utc).isoformat(),
                "status": "blocked",
                "reason": str(exc),
                "detection": {"valid_views": 0, "requested_views": repeat_args.num_views, "rejected_views": 0},
                "methods": {},
            }
        results.append(compact_stability_result(result, repeat_index, repeat_args.seed))
    return results


def compact_stability_result(result: dict[str, Any], repeat_index: int, seed: int) -> dict[str, Any]:
    compact: dict[str, Any] = {
        "repeat": repeat_index,
        "seed": seed,
        "status": result["status"],
        "detection": result.get("detection", {}),
        "methods": {},
    }
    if result["status"] != "ready":
        compact["reason"] = result.get("reason")
        return compact
    for name, method in result["methods"].items():
        harmonic = method["fourier_residual_diagnostics"]["dominant_nonzero_harmonic"]
        compact["methods"][name] = {
            "center_truth_rms_px": method["center_truth_rms_px"],
            "center_truth_p95_px": method["center_truth_p95_px"],
            "calibration_rms_px": method["calibration"]["rms_px"],
            "fx_rel_error": method["calibration"]["fx_rel_error"],
            "fy_rel_error": method["calibration"]["fy_rel_error"],
            "dominant_harmonic": harmonic["harmonic"],
            "dominant_harmonic_energy_ratio": harmonic["energy_ratio"],
        }
    return compact


def make_scenarios(mode: str) -> list[Scenario]:
    if mode != "fast":
        raise ValueError(mode)
    return [
        Scenario(blur_sigma_px=blur, read_noise_e=noise, gamma=gamma, vignetting=0.12, print_edge_blur_px=print_blur)
        for blur, noise, gamma, print_blur in itertools.product(
            [0.2, 0.8, 1.4],
            [0.0, 2.5],
            [1.0, 2.2],
            [0.0, 1.0],
        )
    ]


def run_once(args: argparse.Namespace, output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    image_dir = output_dir / "images"
    annotation_dir = output_dir / "annotations"
    if not args.no_images:
        image_dir.mkdir(parents=True, exist_ok=True)
        annotation_dir.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(args.seed)
    profile = make_camera_profile(args.profile, args.width, args.height)
    camera_matrix = camera_matrix_from_fov(profile)
    dist_coeffs = np.asarray(profile.dist_coeffs, dtype=np.float64).reshape(-1, 1)
    grid_config = CircleGridConfig(
        cols=args.cols,
        rows=args.rows,
        spacing_m=args.spacing,
        radius_m=args.radius,
        margin_m=args.margin,
        texture_pitch_px=args.texture_pitch_px,
        print_edge_blur_px=args.print_edge_blur_px,
    )
    object_points = circle_object_points(grid_config)
    texture = create_circle_grid_texture(grid_config)
    poses = generate_circle_poses(
        grid_config=grid_config,
        object_points=object_points,
        camera_matrix=camera_matrix,
        dist_coeffs=dist_coeffs,
        image_size=(args.width, args.height),
        count=args.num_views,
        rng=rng,
        profile_name=profile.name,
    )
    condition = CircleRenderCondition(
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
    )
    blob_detector = create_blob_detector(args.width, args.height)

    methods = {
        "opencv_blob": [],
        "conic_center_corrected": [],
        "ellipse_refine": [],
        "zernike_moment": [],
    }
    used_pose_indices: list[int] = []
    per_view: list[dict[str, Any]] = []

    for index, pose in enumerate(poses):
        image = render_circle_grid_view(
            grid_config=grid_config,
            texture=texture,
            camera_matrix=camera_matrix,
            dist_coeffs=dist_coeffs,
            image_size=(args.width, args.height),
            rvec=pose["rvec"],
            tvec=pose["tvec"],
            condition=condition,
            rng=rng,
            background_gray=args.background_gray,
        )
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        truth_centers, _ = cv2.projectPoints(object_points, pose["rvec"], pose["tvec"], camera_matrix, dist_coeffs)
        truth_centers = truth_centers.reshape(-1, 2)
        detected = detect_circle_grid(gray, grid_config, blob_detector)
        row: dict[str, Any] = {"index": index, "status": "skipped", "detected": detected is not None}
        if detected is not None:
            aligned = align_detected_centers_to_truth(detected, truth_centers, grid_config)
            consistency = grid_homography_consistency(object_points, aligned)
            row["grid_consistency"] = consistency
            if (
                consistency["status"] != "ok"
                or consistency["rms_px"] > args.max_grid_homography_rms
                or consistency["max_px"] > args.max_grid_homography_max
            ):
                row.update({"status": "rejected_grid_consistency"})
                per_view.append(row)
                if not args.no_images:
                    write_circle_debug_image(
                        image=image,
                        detected=detected,
                        image_dir=image_dir,
                        annotation_dir=annotation_dir,
                        index=index,
                    )
                continue
            ellipse = refine_centers_ellipse(gray, aligned)
            zernike = refine_centers_zernike_moment(gray, aligned)
            conic_corrected = correct_centers_for_conic_bias(
                object_points=object_points,
                observed_centers=aligned,
                radius_m=grid_config.radius_m,
            )
            methods["opencv_blob"].append(aligned.astype(np.float32))
            methods["conic_center_corrected"].append(conic_corrected.astype(np.float32))
            methods["ellipse_refine"].append(ellipse.astype(np.float32))
            methods["zernike_moment"].append(zernike.astype(np.float32))
            used_pose_indices.append(index)
            row.update(
                {
                    "status": "used",
                    "opencv_truth_rms_px": rms(np.linalg.norm(aligned - truth_centers, axis=1)),
                    "conic_corrected_truth_rms_px": rms(np.linalg.norm(conic_corrected - truth_centers, axis=1)),
                    "ellipse_truth_rms_px": rms(np.linalg.norm(ellipse - truth_centers, axis=1)),
                    "zernike_truth_rms_px": rms(np.linalg.norm(zernike - truth_centers, axis=1)),
                }
            )
        per_view.append(row)

        if not args.no_images:
            write_circle_debug_image(
                image=image,
                detected=detected,
                image_dir=image_dir,
                annotation_dir=annotation_dir,
                index=index,
            )

    valid_views = len(methods["opencv_blob"])
    if valid_views < args.min_views:
        result = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "status": "blocked",
            "reason": f"valid_views={valid_views} < min_views={args.min_views}",
            "per_view": per_view,
        }
        (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        raise RuntimeError(result["reason"])

    used_poses = [poses[index] for index in used_pose_indices]
    method_results = {}
    for name, image_points in methods.items():
        method_results[name] = evaluate_method(
            name=name,
            object_points=object_points,
            image_points=image_points,
            used_poses=used_poses,
            camera_matrix_truth=camera_matrix,
            dist_coeffs_truth=dist_coeffs,
            image_size=(args.width, args.height),
        )

    result = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready",
        "profile": args.profile,
        "image_size": [args.width, args.height],
        "grid": asdict(grid_config),
        "condition": asdict(condition),
        "detection": {
            "valid_views": valid_views,
            "requested_views": len(poses),
            "rejected_views": len([row for row in per_view if str(row["status"]).startswith("rejected")]),
            "used_pose_indices": used_pose_indices,
        },
        "methods": method_results,
        "per_view": per_view,
    }
    return result


def circle_object_points(config: CircleGridConfig) -> np.ndarray:
    points = []
    for row in range(config.rows):
        for col in range(config.cols):
            points.append(
                [
                    config.margin_m + col * config.spacing_m,
                    config.margin_m + row * config.spacing_m,
                    0.0,
                ]
            )
    return np.asarray(points, dtype=np.float64)


def board_size(config: CircleGridConfig) -> tuple[float, float]:
    return (
        2.0 * config.margin_m + (config.cols - 1) * config.spacing_m,
        2.0 * config.margin_m + (config.rows - 1) * config.spacing_m,
    )


def create_circle_grid_texture(config: CircleGridConfig) -> np.ndarray:
    board_w, board_h = board_size(config)
    tex_w = int(round(board_w / config.spacing_m * config.texture_pitch_px))
    tex_h = int(round(board_h / config.spacing_m * config.texture_pitch_px))
    texture = np.full((tex_h, tex_w), 235, dtype=np.uint8)
    px_per_m = config.texture_pitch_px / config.spacing_m
    radius_px = max(2, int(round(config.radius_m * px_per_m)))
    for point in circle_object_points(config):
        center = (int(round(point[0] * px_per_m)), int(round(point[1] * px_per_m)))
        cv2.circle(texture, center, radius_px, 18, thickness=-1, lineType=cv2.LINE_AA)
    if config.print_edge_blur_px > 0:
        texture = cv2.GaussianBlur(texture, (0, 0), config.print_edge_blur_px)
    return texture


def generate_circle_poses(
    grid_config: CircleGridConfig,
    object_points: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    image_size: tuple[int, int],
    count: int,
    rng: np.random.Generator,
    profile_name: str,
) -> list[dict[str, np.ndarray]]:
    width, height = image_size
    board_w, board_h = board_size(grid_config)
    board_center = np.array([[board_w / 2.0], [board_h / 2.0], [0.0]], dtype=np.float64)
    outer_points = np.asarray(
        [
            [0.0, 0.0, 0.0],
            [board_w, 0.0, 0.0],
            [board_w, board_h, 0.0],
            [0.0, board_h, 0.0],
        ],
        dtype=np.float64,
    )
    poses: list[dict[str, np.ndarray]] = []
    distance_range = (0.65, 1.65) if profile_name == "wide" else (1.0, 2.6)
    max_offset = 0.22 if profile_name == "wide" else 0.12
    attempts = 0
    while len(poses) < count and attempts < count * 300:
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
        yaw = float(rng.uniform(-34.0, 34.0))
        pitch = float(rng.uniform(-28.0, 28.0))
        roll = float(rng.uniform(-12.0, 12.0))
        rotation = euler_to_rotation(math.radians(pitch), math.radians(yaw), math.radians(roll))
        tvec = center - rotation @ board_center
        rvec, _ = cv2.Rodrigues(rotation)
        projected, _ = cv2.projectPoints(outer_points, rvec, tvec, camera_matrix, dist_coeffs)
        if not is_pose_usable(projected.reshape(-1, 2), width, height):
            continue
        projected_centers, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        visible = count_inside(projected_centers.reshape(-1, 2), width, height, margin=10)
        if visible < 0.78 * len(object_points):
            continue
        poses.append({"rvec": rvec.astype(np.float64), "tvec": tvec.astype(np.float64)})
    if len(poses) < count:
        raise RuntimeError(f"Only generated {len(poses)} usable poses out of requested {count}.")
    return poses


def render_circle_grid_view(
    grid_config: CircleGridConfig,
    texture: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    image_size: tuple[int, int],
    rvec: np.ndarray,
    tvec: np.ndarray,
    condition: CircleRenderCondition,
    rng: np.random.Generator,
    background_gray: int = 152,
) -> np.ndarray:
    width, height = image_size
    board_w, board_h = board_size(grid_config)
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
        borderValue=int(np.clip(background_gray, 0, 255)),
    )
    linear = rendered.astype(np.float32) / 255.0
    gray = apply_imaging_chain_to_gray(
        linear,
        PSFConfig(
            gaussian_sigma_px=condition.blur_sigma_px,
            motion_blur_px=float(condition.motion_blur_px),
        ),
        ISPConfig(
            read_noise_e=condition.read_noise_e,
            full_well_e=condition.full_well_e,
            shot_noise=condition.shot_noise,
            bit_depth=condition.bit_depth,
            gamma=condition.gamma,
            exposure=condition.exposure,
            black_level=condition.black_level,
            vignetting=condition.vignetting,
            jpeg_quality=condition.jpeg_quality,
        ),
        rng,
    )
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def create_blob_detector(width: int, height: int) -> cv2.SimpleBlobDetector:
    params = cv2.SimpleBlobDetector.Params()
    params.filterByColor = True
    params.blobColor = 0
    params.filterByArea = True
    params.minArea = max(8.0, 0.000005 * width * height)
    params.maxArea = max(1000.0, 0.08 * width * height)
    params.filterByCircularity = False
    params.filterByConvexity = False
    params.filterByInertia = False
    params.minDistBetweenBlobs = 3.0
    params.minThreshold = 5.0
    params.maxThreshold = 245.0
    params.thresholdStep = 6.0
    return cv2.SimpleBlobDetector.create(params)


def detect_circle_grid(
    gray: np.ndarray,
    config: CircleGridConfig,
    blob_detector: cv2.SimpleBlobDetector,
) -> np.ndarray | None:
    pattern_size = (config.cols, config.rows)
    for flags in [
        cv2.CALIB_CB_SYMMETRIC_GRID,
        cv2.CALIB_CB_SYMMETRIC_GRID | cv2.CALIB_CB_CLUSTERING,
    ]:
        ok, centers = cv2.findCirclesGrid(gray, pattern_size, flags=flags, blobDetector=blob_detector)
        if ok and centers is not None and len(centers) == config.cols * config.rows:
            return centers.reshape(-1, 2).astype(np.float64)
    return None


def align_detected_centers_to_truth(
    centers: np.ndarray,
    truth_centers: np.ndarray,
    config: CircleGridConfig,
) -> np.ndarray:
    best = centers
    best_error = float("inf")
    for permutation in grid_symmetry_permutations(config.cols, config.rows):
        candidate = centers[permutation]
        error = float(np.mean(np.linalg.norm(candidate - truth_centers, axis=1)))
        if error < best_error:
            best_error = error
            best = candidate
    return best.copy()


def grid_symmetry_permutations(cols: int, rows: int) -> list[np.ndarray]:
    base = np.arange(cols * rows).reshape(rows, cols)
    variants = [
        base,
        np.fliplr(base),
        np.flipud(base),
        np.flipud(np.fliplr(base)),
    ]
    return [variant.reshape(-1) for variant in variants]


def grid_homography_consistency(object_points: np.ndarray, image_points: np.ndarray) -> dict[str, Any]:
    source = object_points[:, :2].astype(np.float64)
    target = image_points.reshape(-1, 2).astype(np.float64)
    homography, inliers = cv2.findHomography(source, target, method=cv2.RANSAC, ransacReprojThreshold=3.0)
    if homography is None:
        return {"status": "failed"}
    projected = cv2.perspectiveTransform(source.reshape(-1, 1, 2).astype(np.float64), homography).reshape(-1, 2)
    errors = np.linalg.norm(projected - target, axis=1)
    inlier_count = int(np.count_nonzero(inliers)) if inliers is not None else 0
    return {
        "status": "ok",
        "rms_px": rms(errors),
        "p95_px": percentile(errors, 95),
        "max_px": float(np.max(errors)),
        "inliers": inlier_count,
        "points": int(len(target)),
    }


def correct_centers_for_conic_bias(
    object_points: np.ndarray,
    observed_centers: np.ndarray,
    radius_m: float,
) -> np.ndarray:
    homography, _ = cv2.findHomography(
        object_points[:, :2].astype(np.float64),
        observed_centers.reshape(-1, 2).astype(np.float64),
        method=0,
    )
    if homography is None or abs(np.linalg.det(homography)) < 1e-12:
        return observed_centers.copy()
    corrected = observed_centers.copy().astype(np.float64)
    for index, point in enumerate(object_points):
        bias = projected_circle_center_bias(homography, point[:2], radius_m)
        if bias is None:
            continue
        if np.linalg.norm(bias) > 4.0:
            continue
        corrected[index] = observed_centers[index] - bias
    return corrected


def projected_circle_center_bias(homography: np.ndarray, center_xy: np.ndarray, radius_m: float) -> np.ndarray | None:
    true_center = apply_homography_point(homography, center_xy)
    if true_center is None:
        return None
    circle_conic = circle_conic_matrix(center_xy, radius_m)
    try:
        homography_inv = np.linalg.inv(homography)
    except np.linalg.LinAlgError:
        return None
    image_conic = homography_inv.T @ circle_conic @ homography_inv
    ellipse_center = conic_center(image_conic)
    if ellipse_center is None or not np.all(np.isfinite(ellipse_center)):
        return None
    return ellipse_center - true_center


def apply_homography_point(homography: np.ndarray, point_xy: np.ndarray) -> np.ndarray | None:
    point_h = np.asarray([point_xy[0], point_xy[1], 1.0], dtype=np.float64)
    projected = homography @ point_h
    if abs(projected[2]) < 1e-12:
        return None
    return projected[:2] / projected[2]


def circle_conic_matrix(center_xy: np.ndarray, radius_m: float) -> np.ndarray:
    x0 = float(center_xy[0])
    y0 = float(center_xy[1])
    r2 = float(radius_m * radius_m)
    return np.asarray(
        [
            [1.0, 0.0, -x0],
            [0.0, 1.0, -y0],
            [-x0, -y0, x0 * x0 + y0 * y0 - r2],
        ],
        dtype=np.float64,
    )


def conic_center(conic: np.ndarray) -> np.ndarray | None:
    a = conic[:2, :2]
    b = conic[:2, 2]
    try:
        return -np.linalg.solve(a, b)
    except np.linalg.LinAlgError:
        return None


def write_circle_debug_image(
    image: np.ndarray,
    detected: np.ndarray | None,
    image_dir: Path,
    annotation_dir: Path,
    index: int,
) -> None:
    image_path = image_dir / f"view_{index:03d}.jpg"
    cv2.imwrite(str(image_path), image, [int(cv2.IMWRITE_JPEG_QUALITY), 94])
    annotated = image.copy()
    if detected is not None:
        for center in detected.reshape(-1, 2):
            cv2.drawMarker(
                annotated,
                (int(round(center[0])), int(round(center[1]))),
                (0, 0, 255),
                markerType=cv2.MARKER_CROSS,
                markerSize=10,
                thickness=1,
            )
    cv2.imwrite(str(annotation_dir / image_path.name), annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 92])


def refine_centers_ellipse(gray: np.ndarray, centers: np.ndarray) -> np.ndarray:
    patch_radius = estimate_patch_radius(centers)
    refined = centers.copy().astype(np.float64)
    for index, center in enumerate(centers):
        fit = fit_local_ellipse(gray, center, patch_radius)
        if fit is None:
            continue
        displacement = np.linalg.norm(fit - center)
        if displacement <= max(1.5, 0.22 * patch_radius):
            refined[index] = fit
    return refined


def refine_centers_zernike_moment(gray: np.ndarray, centers: np.ndarray) -> np.ndarray:
    patch_radius = estimate_patch_radius(centers)
    refined = centers.copy().astype(np.float64)
    for index, center in enumerate(centers):
        fit = fit_local_zernike_moment(gray, center, patch_radius)
        if fit is None:
            continue
        displacement = np.linalg.norm(fit - center)
        if displacement <= max(1.5, 0.22 * patch_radius):
            refined[index] = fit
    return refined


def estimate_patch_radius(centers: np.ndarray) -> int:
    diff = centers[:, None, :] - centers[None, :, :]
    dist = np.linalg.norm(diff, axis=2)
    dist[dist < 1e-9] = np.inf
    nearest = float(np.median(np.min(dist, axis=1)))
    return int(np.clip(round(0.48 * nearest), 8, 80))


def fit_local_ellipse(gray: np.ndarray, center: np.ndarray, patch_radius: int) -> np.ndarray | None:
    patch, origin = extract_patch(gray, center, patch_radius)
    if patch is None:
        return None
    blurred = cv2.GaussianBlur(patch, (0, 0), 0.7)
    _, binary = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None
    patch_center = center - origin
    contour = min(contours, key=lambda item: abs(cv2.contourArea(item)) * 0.01 + contour_center_distance(item, patch_center))
    if len(contour) < 5 or cv2.contourArea(contour) < 8.0:
        return None
    ellipse = cv2.fitEllipse(contour)
    fit_center = np.asarray(ellipse[0], dtype=np.float64) + origin
    return fit_center


def contour_center_distance(contour: np.ndarray, center: np.ndarray) -> float:
    moments = cv2.moments(contour)
    if abs(moments["m00"]) < 1e-9:
        pts = contour.reshape(-1, 2)
        centroid = np.mean(pts, axis=0)
    else:
        centroid = np.asarray([moments["m10"] / moments["m00"], moments["m01"] / moments["m00"]], dtype=np.float64)
    return float(np.linalg.norm(centroid - center))


def fit_local_zernike_moment(gray: np.ndarray, center: np.ndarray, patch_radius: int) -> np.ndarray | None:
    patch, origin = extract_patch(gray, center, patch_radius)
    if patch is None:
        return None
    patch_float = patch.astype(np.float64)
    low, high = np.percentile(patch_float, [5, 95])
    scale = max(high - low, 1.0)
    weights = np.clip((high - patch_float) / scale, 0.0, 1.0)
    height, width = patch.shape
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)
    local_center = center - origin
    x = (xx - local_center[0]) / max(patch_radius, 1)
    y = (yy - local_center[1]) / max(patch_radius, 1)
    radius2 = x * x + y * y
    support = radius2 <= 1.0
    if np.count_nonzero(support) < 20:
        return None
    w = weights * support
    total = float(np.sum(w))
    if total < 1e-6:
        return None
    # Low-order Zernike moments on the unit disk. A11 is equivalent to a
    # rotation-aware first moment; using it here gives a cheap center update.
    a00 = total / math.pi
    a11 = (2.0 / math.pi) * np.sum(w * (x - 1j * y))
    offset_norm = np.asarray([np.real(a11) / (2.0 * a00), -np.imag(a11) / (2.0 * a00)], dtype=np.float64)
    candidate = center + offset_norm * patch_radius
    return candidate


def extract_patch(gray: np.ndarray, center: np.ndarray, patch_radius: int) -> tuple[np.ndarray, np.ndarray] | tuple[None, None]:
    x0 = int(math.floor(center[0] - patch_radius))
    y0 = int(math.floor(center[1] - patch_radius))
    x1 = int(math.ceil(center[0] + patch_radius + 1))
    y1 = int(math.ceil(center[1] + patch_radius + 1))
    if x0 < 0 or y0 < 0 or x1 > gray.shape[1] or y1 > gray.shape[0]:
        return None, None
    return gray[y0:y1, x0:x1], np.asarray([x0, y0], dtype=np.float64)


def evaluate_method(
    name: str,
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    used_poses: list[dict[str, np.ndarray]],
    camera_matrix_truth: np.ndarray,
    dist_coeffs_truth: np.ndarray,
    image_size: tuple[int, int],
) -> dict[str, Any]:
    truth_errors = []
    for points, pose in zip(image_points, used_poses):
        truth, _ = cv2.projectPoints(object_points, pose["rvec"], pose["tvec"], camera_matrix_truth, dist_coeffs_truth)
        truth_errors.extend(np.linalg.norm(points - truth.reshape(-1, 2), axis=1).astype(np.float64).tolist())
    calibration = calibrate_circle_points(
        object_points=[object_points.astype(np.float32) for _ in image_points],
        image_points=[points.astype(np.float32) for points in image_points],
        image_size=image_size,
        camera_matrix_guess=camera_matrix_truth,
        dist_guess=np.zeros((5, 1), dtype=np.float64),
    )
    reprojection_errors, residual_samples = compute_reprojection_errors(
        object_points,
        image_points,
        calibration[1],
        calibration[2],
        calibration[3],
        calibration[4],
    )
    return {
        "name": name,
        "center_truth_rms_px": rms(truth_errors),
        "center_truth_p95_px": percentile(truth_errors, 95),
        "center_truth_max_px": max(truth_errors) if truth_errors else None,
        "calibration": summarize_calibration(calibration, camera_matrix_truth),
        "computed_reprojection_rms_px": rms(reprojection_errors),
        "computed_reprojection_p95_px": percentile(reprojection_errors, 95),
        "fourier_residual_diagnostics": residual_fourier_diagnostics(residual_samples, image_size),
    }


def calibrate_circle_points(
    object_points: list[np.ndarray],
    image_points: list[np.ndarray],
    image_size: tuple[int, int],
    camera_matrix_guess: np.ndarray,
    dist_guess: np.ndarray,
) -> tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]]:
    return cv2.calibrateCamera(
        objectPoints=object_points,
        imagePoints=image_points,
        imageSize=image_size,
        cameraMatrix=camera_matrix_guess.copy(),
        distCoeffs=dist_guess.copy(),
        flags=cv2.CALIB_USE_INTRINSIC_GUESS,
        criteria=CALIBRATION_CRITERIA,
    )


def summarize_calibration(
    calibration: tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]],
    truth_camera_matrix: np.ndarray,
) -> dict[str, Any]:
    rms_px, camera_matrix, dist_coeffs, _, _ = calibration
    return {
        "rms_px": float(rms_px),
        "fx_rel_error": safe_div(camera_matrix[0, 0] - truth_camera_matrix[0, 0], truth_camera_matrix[0, 0]),
        "fy_rel_error": safe_div(camera_matrix[1, 1] - truth_camera_matrix[1, 1], truth_camera_matrix[1, 1]),
        "cx_error_px": float(camera_matrix[0, 2] - truth_camera_matrix[0, 2]),
        "cy_error_px": float(camera_matrix[1, 2] - truth_camera_matrix[1, 2]),
        "camera_matrix": camera_matrix.tolist(),
        "dist_coeffs": dist_coeffs.reshape(-1).tolist(),
    }


def compute_reprojection_errors(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: tuple[np.ndarray, ...],
    tvecs: tuple[np.ndarray, ...],
) -> tuple[list[float], list[dict[str, float]]]:
    errors: list[float] = []
    samples: list[dict[str, float]] = []
    for points, rvec, tvec in zip(image_points, rvecs, tvecs):
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        projected_2d = projected.reshape(-1, 2)
        diff = projected_2d - points.reshape(-1, 2)
        values = np.linalg.norm(diff, axis=1)
        errors.extend(values.astype(np.float64).tolist())
        for xy, residual in zip(projected_2d, diff):
            samples.append(
                {
                    "x": float(xy[0]),
                    "y": float(xy[1]),
                    "rx": float(residual[0]),
                    "ry": float(residual[1]),
                }
            )
    return errors, samples


def residual_fourier_diagnostics(samples: list[dict[str, float]], image_size: tuple[int, int]) -> dict[str, Any]:
    if not samples:
        return {"status": "empty"}
    width, height = image_size
    center = np.asarray([(width - 1.0) / 2.0, (height - 1.0) / 2.0], dtype=np.float64)
    coords = np.asarray([[sample["x"], sample["y"]] for sample in samples], dtype=np.float64)
    residuals = np.asarray([[sample["rx"], sample["ry"]] for sample in samples], dtype=np.float64)
    rel = coords - center
    theta = np.arctan2(rel[:, 1], rel[:, 0])
    radius = np.linalg.norm(rel, axis=1)
    radial_unit = rel / np.maximum(radius[:, None], 1e-9)
    tangent_unit = np.column_stack([-radial_unit[:, 1], radial_unit[:, 0]])
    radial = np.sum(residuals * radial_unit, axis=1)
    tangential = np.sum(residuals * tangent_unit, axis=1)
    radial -= np.mean(radial)
    tangential -= np.mean(tangential)
    total_energy = float(np.mean(radial * radial + tangential * tangential))
    harmonics = []
    for harmonic in range(0, 9):
        basis = np.exp(-1j * harmonic * theta)
        radial_coeff = np.mean(radial * basis)
        tangential_coeff = np.mean(tangential * basis)
        energy = float(abs(radial_coeff) ** 2 + abs(tangential_coeff) ** 2)
        harmonics.append(
            {
                "harmonic": harmonic,
                "energy": energy,
                "energy_ratio": safe_div(energy, total_energy),
                "radial_abs": float(abs(radial_coeff)),
                "tangential_abs": float(abs(tangential_coeff)),
            }
        )
    dominant = max(harmonics[1:], key=lambda item: item["energy_ratio"]) if len(harmonics) > 1 else harmonics[0]
    return {
        "status": "ok",
        "sample_count": len(samples),
        "total_energy_px2": total_energy,
        "dominant_nonzero_harmonic": dominant,
        "harmonics": harmonics,
    }


def safe_div(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return float(numerator / denominator)


def write_summary(path: Path, result: dict[str, Any]) -> None:
    lines = [
        "# Circle Grid Rehearsal",
        "",
        f"- status: {result['status']}",
        f"- valid views: {result['detection']['valid_views']}/{result['detection']['requested_views']}",
        f"- grid: {result['grid']['cols']} x {result['grid']['rows']}",
        "",
        "| method | center RMS px | center p95 px | calib RMS px | reproj RMS px | fx err | dominant harmonic | harmonic energy ratio |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, method in result["methods"].items():
        calibration = method["calibration"]
        harmonic = method["fourier_residual_diagnostics"]["dominant_nonzero_harmonic"]
        lines.append(
            "| "
            + " | ".join(
                [
                    name,
                    f"{method['center_truth_rms_px']:.6f}",
                    f"{method['center_truth_p95_px']:.6f}",
                    f"{calibration['rms_px']:.6f}",
                    f"{method['computed_reprojection_rms_px']:.6f}",
                    f"{100.0 * calibration['fx_rel_error']:.4f}%",
                    str(harmonic["harmonic"]),
                    f"{harmonic['energy_ratio']:.6f}",
                ]
            )
            + " |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_sensitivity_summary(path: Path, results: list[dict[str, Any]]) -> None:
    lines = [
        "# Circle Grid Sensitivity Summary",
        "",
        "| blur | noise e | gamma | print blur | method | center RMS px | calib RMS px | fx err | harmonic | energy ratio |",
        "|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|",
    ]
    for result in results:
        scenario = result["scenario"]
        if result["status"] != "ready":
            lines.append(
                "| "
                + " | ".join(
                    [
                        f"{scenario['blur_sigma_px']:.2f}",
                        f"{scenario['read_noise_e']:.1f}",
                        f"{scenario['gamma']:.1f}",
                        f"{scenario['print_edge_blur_px']:.1f}",
                        "blocked",
                        "nan",
                        "nan",
                        "nan",
                        "nan",
                        "nan",
                    ]
                )
                + " |"
            )
            continue
        for name, method in result["methods"].items():
            calibration = method["calibration"]
            harmonic = method["fourier_residual_diagnostics"]["dominant_nonzero_harmonic"]
            lines.append(
                "| "
                + " | ".join(
                    [
                        f"{scenario['blur_sigma_px']:.2f}",
                        f"{scenario['read_noise_e']:.1f}",
                        f"{scenario['gamma']:.1f}",
                        f"{scenario['print_edge_blur_px']:.1f}",
                        name,
                        f"{method['center_truth_rms_px']:.5f}",
                        f"{calibration['rms_px']:.5f}",
                        f"{100.0 * calibration['fx_rel_error']:.4f}%",
                        str(harmonic["harmonic"]),
                        f"{harmonic['energy_ratio']:.5f}",
                    ]
                )
                + " |"
            )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_stability_summary(path: Path, results: list[dict[str, Any]]) -> None:
    ready = [result for result in results if result["status"] == "ready"]
    blocked = [result for result in results if result["status"] != "ready"]
    rejected_views = [int(result.get("detection", {}).get("rejected_views", 0)) for result in ready]
    valid_views = [int(result.get("detection", {}).get("valid_views", 0)) for result in ready]
    lines = [
        "# Circle Grid Stability Summary",
        "",
        f"- repeats: {len(results)}",
        f"- ready: {len(ready)}",
        f"- blocked: {len(blocked)}",
        f"- blocked rate: {safe_div(len(blocked), len(results)):.6%}",
        f"- valid views median: {median_or_none(valid_views)}",
        f"- rejected views median: {median_or_none(rejected_views)}",
        "",
        "| method | center RMS median | center RMS p95 | center RMS max | calib RMS median | calib RMS p95 | abs fx err median | abs fx err p95 | abs fx err max | dominant harmonics |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    method_names = sorted({name for result in ready for name in result["methods"]})
    for name in method_names:
        method_rows = [result["methods"][name] for result in ready if name in result["methods"]]
        center = [float(row["center_truth_rms_px"]) for row in method_rows]
        calib = [float(row["calibration_rms_px"]) for row in method_rows]
        fx_abs = [abs(float(row["fx_rel_error"])) for row in method_rows]
        harmonics = [int(row["dominant_harmonic"]) for row in method_rows]
        lines.append(
            "| "
            + " | ".join(
                [
                    name,
                    format_stat(center, "median"),
                    format_stat(center, "p95"),
                    format_stat(center, "max"),
                    format_stat(calib, "median"),
                    format_stat(calib, "p95"),
                    f"{100.0 * stat_value(fx_abs, 'median'):.6f}%",
                    f"{100.0 * stat_value(fx_abs, 'p95'):.6f}%",
                    f"{100.0 * stat_value(fx_abs, 'max'):.6f}%",
                    harmonic_counts(harmonics),
                ]
            )
            + " |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def stat_value(values: list[float], mode: str) -> float:
    if not values:
        return float("nan")
    array = np.asarray(values, dtype=np.float64)
    if mode == "median":
        return float(np.median(array))
    if mode == "p95":
        return float(np.percentile(array, 95))
    if mode == "max":
        return float(np.max(array))
    raise ValueError(mode)


def format_stat(values: list[float], mode: str) -> str:
    return f"{stat_value(values, mode):.6f}"


def median_or_none(values: list[int]) -> str:
    if not values:
        return "n/a"
    return f"{float(np.median(np.asarray(values, dtype=np.float64))):.1f}"


def harmonic_counts(values: list[int]) -> str:
    if not values:
        return "n/a"
    counts: dict[int, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return ", ".join(f"{key}:{counts[key]}" for key in sorted(counts))


if __name__ == "__main__":
    raise SystemExit(main())
