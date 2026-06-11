#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.workflows.charuco_rehearsal import (  # noqa: E402
    BoardConfig,
    RenderCondition,
    apply_optics,
    apply_sensor_isp,
    camera_matrix_from_fov,
    create_detector,
    generate_poses,
    make_camera_profile,
    percentile,
    rms,
)
from tennisbotcv.calibration.workflows.board_warp_sensitivity import (  # noqa: E402
    apply_warp,
    board_warp_basis,
    true_warp_coefficients,
)


CALIBRATION_CRITERIA = (
    cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
    200,
    1e-12,
)


def main() -> int:
    return run_warped_board_image_rehearsal(parse_args())


def run_warped_board_image_rehearsal(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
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
    board_config = BoardConfig(
        squares_x=args.squares_x,
        squares_y=args.squares_y,
        square_length_m=args.square_length,
        marker_length_m=args.marker_length,
        dictionary=args.dictionary,
        texture_square_px=args.texture_square_px,
    )
    board, texture = create_board_texture(board_config)
    detector = create_detector(board)
    nominal_corners = board.getChessboardCorners().astype(np.float64)
    basis = board_warp_basis(nominal_corners)
    warp_coeffs = true_warp_coefficients(args.warp_mm)
    true_corners_3d = apply_warp(nominal_corners, basis, warp_coeffs)
    poses = generate_poses(
        board=board,
        board_config=board_config,
        camera_matrix=camera_matrix,
        dist_coeffs=dist_coeffs,
        image_size=(args.width, args.height),
        count=args.num_views,
        rng=rng,
        profile_name=profile.name,
    )
    condition = RenderCondition(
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
        distortion_scale=1.0,
    )

    images: list[np.ndarray] = []
    all_ids: list[np.ndarray] = []
    all_corners: list[np.ndarray] = []
    used_poses: list[dict[str, np.ndarray]] = []
    per_view: list[dict[str, Any]] = []
    corner_truth_errors: list[float] = []

    for index, pose in enumerate(poses):
        image = render_warped_board_image(
            board_config=board_config,
            texture=texture,
            warp_coeffs=warp_coeffs,
            camera_matrix=camera_matrix,
            dist_coeffs=dist_coeffs,
            image_size=(args.width, args.height),
            rvec=pose["rvec"],
            tvec=pose["tvec"],
            condition=condition,
            mesh_subdiv=args.mesh_subdiv,
            rng=rng,
        )
        corners, ids, marker_corners, marker_ids = detector.detectBoard(image)
        count = 0 if ids is None else int(len(ids))
        row: dict[str, Any] = {"index": index, "corners": count, "status": "skipped"}
        if ids is not None and corners is not None and count >= args.min_corners:
            errors = corner_truth_error_for_view(
                true_corners_3d=true_corners_3d,
                corners=corners,
                ids=ids,
                rvec=pose["rvec"],
                tvec=pose["tvec"],
                camera_matrix=camera_matrix,
                dist_coeffs=dist_coeffs,
            )
            row.update(
                {
                    "status": "used",
                    "corner_truth_rms_px": rms(errors),
                    "corner_truth_p95_px": percentile(errors, 95),
                }
            )
            images.append(image)
            all_ids.append(ids)
            all_corners.append(corners)
            used_poses.append(pose)
            corner_truth_errors.extend(float(value) for value in errors)
        per_view.append(row)

        if not args.no_images:
            image_path = image_dir / f"view_{index:03d}.jpg"
            cv2.imwrite(str(image_path), image, [int(cv2.IMWRITE_JPEG_QUALITY), 94])
            annotated = image.copy()
            if marker_corners is not None and marker_ids is not None:
                cv2.aruco.drawDetectedMarkers(annotated, marker_corners, marker_ids)
            if corners is not None and ids is not None:
                cv2.aruco.drawDetectedCornersCharuco(annotated, corners, ids)
            cv2.imwrite(str(annotation_dir / image_path.name), annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 92])

    if len(all_corners) < args.min_views:
        result = {
            "status": "blocked",
            "reason": f"valid_views={len(all_corners)} < min_views={args.min_views}",
            "per_view": per_view,
        }
        (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        raise RuntimeError(result["reason"])

    flat_calibration = calibrate_variable_points(
        nominal_corners,
        all_ids,
        all_corners,
        (args.width, args.height),
        camera_matrix,
        np.zeros((5, 1), dtype=np.float64),
    )
    oracle_calibration = calibrate_variable_points(
        true_corners_3d,
        all_ids,
        all_corners,
        (args.width, args.height),
        camera_matrix,
        dist_coeffs,
    )
    compensated = compensate_warp_from_image_detections(
        nominal_points=nominal_corners,
        basis=basis,
        image_points=all_corners,
        ids_list=all_ids,
        image_size=(args.width, args.height),
        initial=flat_calibration,
        truth_camera_matrix=camera_matrix,
        true_coeffs=warp_coeffs,
        rounds=args.compensation_rounds,
    )

    result = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "profile": args.profile,
        "board": asdict(board_config),
        "image_size": [args.width, args.height],
        "condition": asdict(condition),
        "warp": {
            "warp_mm": args.warp_mm,
            "coeffs_m": warp_coeffs.tolist(),
            "mesh_subdiv": args.mesh_subdiv,
        },
        "detection": {
            "valid_views": len(all_corners),
            "requested_views": len(poses),
            "corner_truth_rms_px": rms(corner_truth_errors),
            "corner_truth_p95_px": percentile(corner_truth_errors, 95),
            "corner_truth_max_px": max(corner_truth_errors) if corner_truth_errors else None,
        },
        "flat_board": summarize_calibration(flat_calibration, camera_matrix),
        "oracle_true_board": summarize_calibration(oracle_calibration, camera_matrix),
        "compensated_board": compensated,
        "per_view": per_view,
    }
    (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    write_summary(output_dir / "summary.md", result)
    print(f"valid_views={len(all_corners)}/{len(poses)}")
    print(f"corner_truth_rms={result['detection']['corner_truth_rms_px']:.6f}px")
    print(f"flat_rms={result['flat_board']['rms_px']:.6f}px")
    print(f"compensated_rms={result['compensated_board']['rms_px']:.6f}px")
    print(f"oracle_rms={result['oracle_true_board']['rms_px']:.6f}px")
    print(f"saved={output_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render warped ChArUco board images and test board-shape compensation.")
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/warped_board_image")
    parser.add_argument("--profile", choices=["wide", "tele"], default="wide")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--num-views", type=int, default=24)
    parser.add_argument("--min-views", type=int, default=8)
    parser.add_argument("--min-corners", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20260609)
    parser.add_argument("--squares-x", type=int, default=7)
    parser.add_argument("--squares-y", type=int, default=5)
    parser.add_argument("--square-length", type=float, default=0.0587)
    parser.add_argument("--marker-length", type=float, default=0.044025)
    parser.add_argument("--texture-square-px", type=int, default=180)
    parser.add_argument("--dictionary", default="DICT_4X4_50")
    parser.add_argument("--warp-mm", type=float, default=3.0)
    parser.add_argument("--mesh-subdiv", type=int, default=5)
    parser.add_argument("--blur-sigma", type=float, default=0.7)
    parser.add_argument("--motion-blur", type=int, default=0)
    parser.add_argument("--read-noise", type=float, default=2.0)
    parser.add_argument("--full-well", type=float, default=9000.0)
    parser.add_argument("--no-shot-noise", action="store_true")
    parser.add_argument("--bit-depth", type=int, default=10)
    parser.add_argument("--gamma", type=float, default=2.2)
    parser.add_argument("--exposure", type=float, default=0.86)
    parser.add_argument("--black-level", type=float, default=0.01)
    parser.add_argument("--vignetting", type=float, default=0.16)
    parser.add_argument("--jpeg-quality", type=int, default=0)
    parser.add_argument("--compensation-rounds", type=int, default=3)
    parser.add_argument("--no-images", action="store_true")
    return parser.parse_args()


def create_board_texture(board_config: BoardConfig) -> tuple[cv2.aruco.CharucoBoard, np.ndarray]:
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, board_config.dictionary))
    board = cv2.aruco.CharucoBoard(
        (board_config.squares_x, board_config.squares_y),
        board_config.square_length_m,
        board_config.marker_length_m,
        dictionary,
    )
    texture = board.generateImage(
        (
            board_config.squares_x * board_config.texture_square_px,
            board_config.squares_y * board_config.texture_square_px,
        ),
        marginSize=0,
    )
    return board, texture


def render_warped_board_image(
    board_config: BoardConfig,
    texture: np.ndarray,
    warp_coeffs: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    image_size: tuple[int, int],
    rvec: np.ndarray,
    tvec: np.ndarray,
    condition: RenderCondition,
    mesh_subdiv: int,
    rng: np.random.Generator,
) -> np.ndarray:
    width, height = image_size
    tex_h, tex_w = texture.shape[:2]
    canvas = np.full((height, width), 154, dtype=np.uint8)
    board_w = board_config.squares_x * board_config.square_length_m
    board_h = board_config.squares_y * board_config.square_length_m
    x_steps = max(1, board_config.squares_x * mesh_subdiv)
    y_steps = max(1, board_config.squares_y * mesh_subdiv)

    for row in range(y_steps):
        for col in range(x_steps):
            u0 = col / x_steps
            u1 = (col + 1) / x_steps
            v0 = row / y_steps
            v1 = (row + 1) / y_steps
            src = np.asarray(
                [
                    [u0 * (tex_w - 1), v0 * (tex_h - 1)],
                    [u1 * (tex_w - 1), v0 * (tex_h - 1)],
                    [u1 * (tex_w - 1), v1 * (tex_h - 1)],
                    [u0 * (tex_w - 1), v1 * (tex_h - 1)],
                ],
                dtype=np.float32,
            )
            xy = np.asarray(
                [
                    [u0 * board_w, v0 * board_h],
                    [u1 * board_w, v0 * board_h],
                    [u1 * board_w, v1 * board_h],
                    [u0 * board_w, v1 * board_h],
                ],
                dtype=np.float64,
            )
            points_3d = np.column_stack([xy, continuous_warp_z(xy, board_config, warp_coeffs)])
            dst, _ = cv2.projectPoints(points_3d, rvec, tvec, camera_matrix, dist_coeffs)
            dst = dst.reshape(-1, 2).astype(np.float32)
            if not quad_might_be_visible(dst, width, height):
                continue
            hmat = cv2.getPerspectiveTransform(src, dst)
            source_mask = np.zeros(texture.shape[:2], dtype=np.uint8)
            cv2.fillConvexPoly(source_mask, np.round(src).astype(np.int32), 255)
            warped = cv2.warpPerspective(texture, hmat, (width, height), flags=cv2.INTER_LINEAR)
            mask = cv2.warpPerspective(source_mask, hmat, (width, height), flags=cv2.INTER_NEAREST)
            canvas[mask > 0] = warped[mask > 0]

    linear = canvas.astype(np.float32) / 255.0
    linear = apply_optics(linear, condition)
    return apply_sensor_isp(linear, condition, rng)


def continuous_warp_z(xy: np.ndarray, board_config: BoardConfig, coeffs: np.ndarray) -> np.ndarray:
    inner_w = max(1, board_config.squares_x - 2) * board_config.square_length_m
    inner_h = max(1, board_config.squares_y - 2) * board_config.square_length_m
    center = np.asarray([board_config.squares_x * board_config.square_length_m / 2.0, board_config.squares_y * board_config.square_length_m / 2.0])
    x = 2.0 * (xy[:, 0] - center[0]) / max(inner_w, 1e-9)
    y = 2.0 * (xy[:, 1] - center[1]) / max(inner_h, 1e-9)
    basis = np.column_stack([x * x + y * y, x * x - y * y, x * y, x * x * y - x * y * y])
    basis -= inner_basis_mean(board_config)
    return basis @ coeffs


def inner_basis_mean(board_config: BoardConfig) -> np.ndarray:
    cols = board_config.squares_x - 1
    rows = board_config.squares_y - 1
    xy = []
    for row in range(rows):
        for col in range(cols):
            xy.append([(col + 1) * board_config.square_length_m, (row + 1) * board_config.square_length_m])
    xy_array = np.asarray(xy, dtype=np.float64)
    inner_w = max(1, board_config.squares_x - 2) * board_config.square_length_m
    inner_h = max(1, board_config.squares_y - 2) * board_config.square_length_m
    center = np.asarray([board_config.squares_x * board_config.square_length_m / 2.0, board_config.squares_y * board_config.square_length_m / 2.0])
    x = 2.0 * (xy_array[:, 0] - center[0]) / max(inner_w, 1e-9)
    y = 2.0 * (xy_array[:, 1] - center[1]) / max(inner_h, 1e-9)
    basis = np.column_stack([x * x + y * y, x * x - y * y, x * y, x * x * y - x * y * y])
    return np.mean(basis, axis=0, keepdims=True)


def quad_might_be_visible(quad: np.ndarray, width: int, height: int) -> bool:
    if np.all(quad[:, 0] < -10) or np.all(quad[:, 0] > width + 10):
        return False
    if np.all(quad[:, 1] < -10) or np.all(quad[:, 1] > height + 10):
        return False
    return abs(cv2.contourArea(quad.astype(np.float32))) > 1.0


def corner_truth_error_for_view(
    true_corners_3d: np.ndarray,
    corners: np.ndarray,
    ids: np.ndarray,
    rvec: np.ndarray,
    tvec: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> np.ndarray:
    selected = true_corners_3d[ids.reshape(-1).astype(int)]
    projected, _ = cv2.projectPoints(selected, rvec, tvec, camera_matrix, dist_coeffs)
    return np.linalg.norm(corners.reshape(-1, 2).astype(np.float64) - projected.reshape(-1, 2), axis=1)


def calibrate_variable_points(
    object_points_all: np.ndarray,
    ids_list: list[np.ndarray],
    corners_list: list[np.ndarray],
    image_size: tuple[int, int],
    camera_matrix_guess: np.ndarray,
    dist_guess: np.ndarray,
) -> tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]]:
    object_points = [object_points_all[ids.reshape(-1).astype(int)].astype(np.float32) for ids in ids_list]
    image_points = [corners.reshape(-1, 2).astype(np.float32) for corners in corners_list]
    return cv2.calibrateCamera(
        objectPoints=object_points,
        imagePoints=image_points,
        imageSize=image_size,
        cameraMatrix=camera_matrix_guess.copy(),
        distCoeffs=dist_guess.copy(),
        flags=cv2.CALIB_USE_INTRINSIC_GUESS,
        criteria=CALIBRATION_CRITERIA,
    )


def compensate_warp_from_image_detections(
    nominal_points: np.ndarray,
    basis: np.ndarray,
    image_points: list[np.ndarray],
    ids_list: list[np.ndarray],
    image_size: tuple[int, int],
    initial: tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]],
    truth_camera_matrix: np.ndarray,
    true_coeffs: np.ndarray,
    rounds: int,
) -> dict[str, Any]:
    coeffs = np.zeros(basis.shape[1], dtype=np.float64)
    current = initial
    best = initial
    best_coeffs = coeffs.copy()
    best_rms = float(initial[0])
    history: list[dict[str, Any]] = []
    for index in range(rounds):
        _, camera_matrix, dist_coeffs, rvecs, tvecs = current
        delta = estimate_warp_delta_variable(
            nominal_points,
            basis,
            coeffs,
            ids_list,
            image_points,
            camera_matrix,
            dist_coeffs,
            rvecs,
            tvecs,
        )
        coeffs = np.clip(coeffs + delta, -0.02, 0.02)
        warped = apply_warp(nominal_points, basis, coeffs)
        try:
            current = calibrate_variable_points(warped, ids_list, image_points, image_size, camera_matrix, dist_coeffs)
        except cv2.error as exc:
            history.append({"round": index + 1, "status": f"blocked: {str(exc).splitlines()[0]}"})
            break
        summary = summarize_calibration(current, truth_camera_matrix)
        summary["round"] = index + 1
        summary["estimated_coeffs_m"] = coeffs.tolist()
        summary["coeff_error_mm_rms"] = float(np.sqrt(np.mean((coeffs - true_coeffs) ** 2)) * 1000.0)
        history.append(summary)
        if float(summary["rms_px"]) < best_rms:
            best = current
            best_coeffs = coeffs.copy()
            best_rms = float(summary["rms_px"])
    output = summarize_calibration(best, truth_camera_matrix)
    output["rounds"] = history
    output["estimated_coeffs_m"] = best_coeffs.tolist()
    output["coeff_error_mm_rms"] = float(np.sqrt(np.mean((best_coeffs - true_coeffs) ** 2)) * 1000.0)
    return output


def estimate_warp_delta_variable(
    nominal_points: np.ndarray,
    basis: np.ndarray,
    coeffs: np.ndarray,
    ids_list: list[np.ndarray],
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: tuple[np.ndarray, ...],
    tvecs: tuple[np.ndarray, ...],
) -> np.ndarray:
    base = residual_variable(nominal_points, basis, coeffs, ids_list, image_points, camera_matrix, dist_coeffs, rvecs, tvecs)
    step = 2e-5
    columns = []
    for index in range(len(coeffs)):
        trial = coeffs.copy()
        trial[index] += step
        residual = residual_variable(nominal_points, basis, trial, ids_list, image_points, camera_matrix, dist_coeffs, rvecs, tvecs)
        columns.append((residual - base) / step)
    jacobian = np.column_stack(columns)
    damping = 1e-5 * np.eye(jacobian.shape[1])
    try:
        return np.linalg.solve(jacobian.T @ jacobian + damping, -jacobian.T @ base)
    except np.linalg.LinAlgError:
        return np.zeros_like(coeffs)


def residual_variable(
    nominal_points: np.ndarray,
    basis: np.ndarray,
    coeffs: np.ndarray,
    ids_list: list[np.ndarray],
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: tuple[np.ndarray, ...],
    tvecs: tuple[np.ndarray, ...],
) -> np.ndarray:
    warped = apply_warp(nominal_points, basis, coeffs)
    values = []
    for ids, image, rvec, tvec in zip(ids_list, image_points, rvecs, tvecs):
        obj = warped[ids.reshape(-1).astype(int)]
        projected, _ = cv2.projectPoints(obj, rvec, tvec, camera_matrix, dist_coeffs)
        values.append((projected.reshape(-1, 2) - image.reshape(-1, 2)).reshape(-1))
    return np.concatenate(values).astype(np.float64)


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


def write_summary(path: Path, result: dict[str, Any]) -> None:
    flat = result["flat_board"]
    oracle = result["oracle_true_board"]
    comp = result["compensated_board"]
    lines = [
        "# Warped Board Image Rehearsal",
        "",
        f"- valid views: {result['detection']['valid_views']}/{result['detection']['requested_views']}",
        f"- detected corner truth RMS: {result['detection']['corner_truth_rms_px']:.6f} px",
        f"- detected corner truth p95: {result['detection']['corner_truth_p95_px']:.6f} px",
        f"- flat-board RMS: {flat['rms_px']:.6f} px",
        f"- compensated RMS: {comp['rms_px']:.6f} px",
        f"- oracle true-board RMS: {oracle['rms_px']:.6f} px",
        f"- flat fx error: {flat['fx_rel_error']:.6%}",
        f"- compensated fx error: {comp['fx_rel_error']:.6%}",
        f"- warp coeff RMS error: {comp['coeff_error_mm_rms']:.6f} mm",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def safe_div(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return float(numerator / denominator)


if __name__ == "__main__":
    raise SystemExit(main())
