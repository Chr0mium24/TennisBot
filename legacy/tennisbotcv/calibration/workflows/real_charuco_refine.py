#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.math_utils import percentile, rms


CALIBRATION_CRITERIA = (
    cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
    200,
    1e-12,
)


@dataclass(frozen=True)
class BoardConfig:
    squares_x: int
    squares_y: int
    square_length_m: float
    marker_length_m: float
    dictionary: str


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def main() -> int:
    return run_real_charuco_refinement(parse_args())


def run_real_charuco_refinement(args: argparse.Namespace) -> int:
    image_dir = Path(args.image_dir)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    annotation_dir = output_dir / "annotations"
    if not args.no_annotations:
        annotation_dir.mkdir(parents=True, exist_ok=True)

    board_config = BoardConfig(
        squares_x=args.squares_x,
        squares_y=args.squares_y,
        square_length_m=args.square_length,
        marker_length_m=args.marker_length,
        dictionary=args.dictionary,
    )
    board = create_board(board_config)
    detector = cv2.aruco.CharucoDetector(board)
    paths = sorted(path for path in image_dir.iterdir() if path.suffix.lower() in IMAGE_SUFFIXES)
    if not paths:
        raise ValueError(f"No calibration images found in {image_dir}")

    image_size: tuple[int, int] | None = None
    images: list[np.ndarray] = []
    image_paths: list[Path] = []
    all_corners: list[np.ndarray] = []
    all_ids: list[np.ndarray] = []
    per_image: list[dict[str, Any]] = []

    for path in paths:
        image = cv2.imread(str(path))
        if image is None:
            per_image.append({"file": path.name, "status": "unreadable", "corners": 0})
            continue
        current_size = (image.shape[1], image.shape[0])
        if image_size is None:
            image_size = current_size
        elif current_size != image_size:
            per_image.append({"file": path.name, "status": "skipped_size_mismatch", "corners": 0})
            continue

        detection_image = resize_for_detection(image, args.detect_width)
        scale = (
            current_size[0] / detection_image.shape[1],
            current_size[1] / detection_image.shape[0],
        )
        corners, ids, marker_corners, marker_ids = detector.detectBoard(detection_image)
        count = 0 if ids is None else int(len(ids))
        row: dict[str, Any] = {"file": path.name, "status": "skipped_few_corners", "corners": count}
        if ids is not None and corners is not None and count >= args.min_corners:
            full_corners = scale_charuco_corners(corners, scale)
            images.append(image)
            image_paths.append(path)
            all_corners.append(full_corners)
            all_ids.append(ids)
            row["status"] = "used"
        per_image.append(row)
        print(f"{path.name}: corners={count} status={row['status']}", flush=True)

    if image_size is None:
        raise ValueError("No readable images found.")
    if len(all_corners) < args.min_images:
        raise ValueError(f"Need at least {args.min_images} valid images, got {len(all_corners)}.")

    baseline_calibration = calibrate_charuco(
        board=board,
        charuco_corners=all_corners,
        charuco_ids=all_ids,
        image_size=image_size,
        camera_matrix_guess=None,
        model=args.calibration_model,
    )
    baseline_summary = summarize_real_calibration(
        board=board,
        calibration=baseline_calibration,
        corners=all_corners,
        ids=all_ids,
    )
    fill_per_image_errors(per_image, image_paths, baseline_summary["view_reprojection_rms_px"], "baseline_rms_px")

    refined_corners = [corners.copy() for corners in all_corners]
    working_k = baseline_calibration[1].copy()
    working_dist = baseline_calibration[2].copy()
    refinement_rounds: list[dict[str, Any]] = []
    refined_calibration = baseline_calibration
    best_round = 0
    best_rms = float(baseline_summary["opencv_rms_px"])
    best_corners = [corners.copy() for corners in all_corners]
    best_calibration = baseline_calibration

    for round_index in range(args.saddle_rounds):
        next_corners: list[np.ndarray] = []
        accepted = 0
        rejected = 0
        pose_failures = 0
        cost_ratios: list[float] = []
        center_std_values: list[float] = []

        for image, corners, ids in zip(images, refined_corners, all_ids):
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float64) / 255.0
            object_points = object_points_for_ids(board, ids)
            image_points = corners.reshape(-1, 2).astype(np.float64)
            pose = estimate_view_pose(object_points, image_points, working_k, working_dist)
            if pose is None:
                pose_failures += 1
                next_corners.append(corners)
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
                    patch_radius=args.saddle_patch_radius,
                    max_iterations=args.saddle_iterations,
                )
                if fit["status"] != "ok":
                    rejected += 1
                    continue
                refined_xy = np.asarray(fit["xy"], dtype=np.float64)
                displacement = float(np.linalg.norm(refined_xy - corner))
                if displacement > max(args.max_displacement_px, args.saddle_patch_radius * 0.45):
                    rejected += 1
                    continue
                view_refined[corner_index, 0, :] = refined_xy.astype(np.float32)
                accepted += 1
                if fit["cost_before"] > 0:
                    cost_ratios.append(float(fit["cost_after"] / fit["cost_before"]))
                if fit["center_std_px"] is not None:
                    center_std_values.append(float(fit["center_std_px"]))
            next_corners.append(view_refined)

        refined_calibration = calibrate_charuco(
            board=board,
            charuco_corners=next_corners,
            charuco_ids=all_ids,
            image_size=image_size,
            camera_matrix_guess=working_k,
            dist_coeffs_guess=working_dist,
            model=args.calibration_model,
        )
        working_k = refined_calibration[1].copy()
        working_dist = refined_calibration[2].copy()
        round_summary = summarize_real_calibration(
            board=board,
            calibration=refined_calibration,
            corners=next_corners,
            ids=all_ids,
        )
        round_summary.update(
            {
                "round": round_index + 1,
                "accepted_corners": accepted,
                "rejected_corners": rejected,
                "pose_failures": pose_failures,
                "cost_ratio_median": percentile(cost_ratios, 50),
                "center_std_median_px": percentile(center_std_values, 50),
                "center_std_p95_px": percentile(center_std_values, 95),
            }
        )
        refinement_rounds.append(round_summary)
        refined_corners = next_corners
        if float(round_summary["opencv_rms_px"]) < best_rms:
            best_round = round_index + 1
            best_rms = float(round_summary["opencv_rms_px"])
            best_corners = [corners.copy() for corners in next_corners]
            best_calibration = refined_calibration

    refined_corners = best_corners
    refined_calibration = best_calibration
    refined_summary = summarize_real_calibration(
        board=board,
        calibration=refined_calibration,
        corners=refined_corners,
        ids=all_ids,
    )
    refined_summary["selected_round"] = best_round
    fill_per_image_errors(per_image, image_paths, refined_summary["view_reprojection_rms_px"], "refined_rms_px")
    movement = corner_movements(all_corners, refined_corners)

    if not args.no_annotations:
        write_annotations(annotation_dir, image_paths, images, all_corners, refined_corners, all_ids)
        write_annotation_index(annotation_dir, per_image)

    result = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": {
            "image_dir": str(image_dir),
            "image_count": len(paths),
            "valid_image_count": len(all_corners),
        },
        "board": {
            "squares_x": board_config.squares_x,
            "squares_y": board_config.squares_y,
            "dictionary": board_config.dictionary,
            "square_length_m": board_config.square_length_m,
            "marker_length_m": board_config.marker_length_m,
        },
        "image_size": list(image_size),
        "detection": {
            "detect_width": args.detect_width,
            "min_corners": args.min_corners,
            "min_images": args.min_images,
        },
        "algorithm": {
            "name": "real_image_saddle_photometric_refinement",
            "saddle_patch_radius": args.saddle_patch_radius,
            "saddle_iterations": args.saddle_iterations,
            "saddle_rounds": args.saddle_rounds,
            "max_displacement_px": args.max_displacement_px,
        },
        "baseline": baseline_summary,
        "refinement_rounds": refinement_rounds,
        "refined": refined_summary,
        "corner_movement": movement,
        "per_image": per_image,
    }
    (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    write_summary(output_dir / "summary.md", result)
    print(f"baseline_rms={baseline_summary['opencv_rms_px']:.6f}px", flush=True)
    print(f"refined_rms={refined_summary['opencv_rms_px']:.6f}px", flush=True)
    print(f"saved={output_dir}", flush=True)
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Apply saddle photometric refinement to real ChArUco images.")
    parser.add_argument("--image-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--squares-x", type=int, default=7)
    parser.add_argument("--squares-y", type=int, default=5)
    parser.add_argument("--square-length", type=float, default=0.0587)
    parser.add_argument("--marker-length", type=float, default=0.044025)
    parser.add_argument("--dictionary", default="DICT_4X4_50")
    parser.add_argument("--min-corners", type=int, default=10)
    parser.add_argument("--min-images", type=int, default=8)
    parser.add_argument("--detect-width", type=int, default=1920)
    parser.add_argument("--calibration-model", choices=["standard5", "rational8"], default="standard5")
    parser.add_argument("--saddle-patch-radius", type=int, default=8)
    parser.add_argument("--saddle-iterations", type=int, default=15)
    parser.add_argument("--saddle-rounds", type=int, default=2)
    parser.add_argument("--max-displacement-px", type=float, default=2.5)
    parser.add_argument("--no-annotations", action="store_true")
    return parser.parse_args()


def create_board(board_config: BoardConfig) -> cv2.aruco.CharucoBoard:
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, board_config.dictionary))
    return cv2.aruco.CharucoBoard(
        (board_config.squares_x, board_config.squares_y),
        board_config.square_length_m,
        board_config.marker_length_m,
        dictionary,
    )


def resize_for_detection(image: np.ndarray, detect_width: int) -> np.ndarray:
    if detect_width <= 0 or image.shape[1] == detect_width:
        return image
    scale = detect_width / image.shape[1]
    detect_height = max(1, int(round(image.shape[0] * scale)))
    return cv2.resize(image, (detect_width, detect_height), interpolation=cv2.INTER_AREA)


def scale_charuco_corners(corners: np.ndarray, scale: tuple[float, float]) -> np.ndarray:
    scaled = corners.copy().astype(np.float32)
    scaled[..., 0] *= scale[0]
    scaled[..., 1] *= scale[1]
    return scaled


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
    initial_residual, _ = saddle_residual(p, xs, ys, samples, axis_x, axis_y)
    initial_cost = float(np.mean(initial_residual * initial_residual))
    best_cost = initial_cost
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
        return {"status": "low_contrast", "cost_before": initial_cost, "cost_after": final_cost}
    if final_cost >= initial_cost:
        return {"status": "no_improvement", "cost_before": initial_cost, "cost_after": final_cost}
    center_std_px = saddle_center_uncertainty(p, xs, ys, samples, axis_x, axis_y, final_residual)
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


def summarize_real_calibration(
    board: cv2.aruco.CharucoBoard,
    calibration: tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]],
    corners: list[np.ndarray],
    ids: list[np.ndarray],
) -> dict[str, Any]:
    opencv_rms, camera_matrix, dist_coeffs, rvecs, tvecs = calibration
    view_errors = compute_reprojection_errors(board, corners, ids, camera_matrix, dist_coeffs, rvecs, tvecs)
    return {
        "status": "ok",
        "opencv_rms_px": float(opencv_rms),
        "computed_reprojection_rms_px": rms(view_errors),
        "computed_reprojection_p95_px": percentile(view_errors, 95),
        "view_reprojection_rms_px": view_errors,
        "camera_matrix": camera_matrix.tolist(),
        "dist_coeffs": dist_coeffs.reshape(-1).tolist(),
    }


def corner_movements(before: list[np.ndarray], after: list[np.ndarray]) -> dict[str, Any]:
    values: list[float] = []
    for before_view, after_view in zip(before, after):
        diff = after_view.reshape(-1, 2) - before_view.reshape(-1, 2)
        values.extend(float(value) for value in np.linalg.norm(diff, axis=1))
    return {
        "rms_px": rms(values),
        "median_px": percentile(values, 50),
        "p95_px": percentile(values, 95),
        "max_px": max(values) if values else None,
    }


def fill_per_image_errors(
    per_image: list[dict[str, Any]],
    used_paths: list[Path],
    view_errors: list[float],
    key: str,
) -> None:
    errors_by_name = {path.name: float(error) for path, error in zip(used_paths, view_errors)}
    for row in per_image:
        if row["file"] in errors_by_name:
            row[key] = errors_by_name[row["file"]]


def write_annotations(
    output_dir: Path,
    paths: list[Path],
    images: list[np.ndarray],
    baseline_corners: list[np.ndarray],
    refined_corners: list[np.ndarray],
    ids_list: list[np.ndarray],
) -> None:
    for path, image, baseline, refined, ids in zip(paths, images, baseline_corners, refined_corners, ids_list):
        annotated = image.copy()
        cv2.aruco.drawDetectedCornersCharuco(annotated, baseline, ids, (0, 180, 255))
        cv2.aruco.drawDetectedCornersCharuco(annotated, refined, ids, (0, 255, 0))
        movement = corner_movements([baseline], [refined])
        label = f"{path.name} orange=baseline green=refined move_p95={movement['p95_px']:.3f}px"
        cv2.rectangle(annotated, (0, 0), (min(annotated.shape[1], 1800), 52), (0, 0, 0), -1)
        cv2.putText(annotated, label, (14, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2, cv2.LINE_AA)
        preview = cv2.resize(
            annotated,
            (1280, max(1, int(round(annotated.shape[0] * 1280 / annotated.shape[1])))),
            interpolation=cv2.INTER_AREA,
        )
        cv2.imwrite(str(output_dir / path.name), preview, [int(cv2.IMWRITE_JPEG_QUALITY), 92])


def write_annotation_index(output_dir: Path, per_image: list[dict[str, Any]]) -> None:
    rows = []
    for row in per_image:
        if row.get("status") != "used":
            continue
        name = str(row["file"])
        baseline = row.get("baseline_rms_px")
        refined = row.get("refined_rms_px")
        rows.append(
            "<figure>"
            f'<a href="{escape(name)}"><img src="{escape(name)}" alt="{escape(name)}"></a>'
            f"<figcaption>{escape(name)} | baseline={float(baseline):.4f}px | refined={float(refined):.4f}px</figcaption>"
            "</figure>"
        )
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Real ChArUco refinement annotations</title>
  <style>
    body {{ margin: 0; font-family: sans-serif; background: #f7f7f4; color: #171717; }}
    header {{ position: sticky; top: 0; background: #fff; border-bottom: 1px solid #ddd; padding: 12px 16px; }}
    main {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 12px; padding: 12px; }}
    figure {{ margin: 0; background: #fff; border: 1px solid #ddd; }}
    img {{ width: 100%; display: block; }}
    figcaption {{ padding: 8px 10px; font-size: 13px; line-height: 1.35; }}
  </style>
</head>
<body>
  <header><strong>Real ChArUco refinement</strong> orange=baseline green=refined</header>
  <main>{''.join(rows)}</main>
</body>
</html>
"""
    (output_dir / "index.html").write_text(html, encoding="utf-8")


def write_summary(path: Path, result: dict[str, Any]) -> None:
    baseline = result["baseline"]
    refined = result["refined"]
    movement = result["corner_movement"]
    lines = [
        "# Real ChArUco Saddle Refinement",
        "",
        f"- image_dir: `{result['source']['image_dir']}`",
        f"- valid images: {result['source']['valid_image_count']}/{result['source']['image_count']}",
        f"- baseline OpenCV RMS: {baseline['opencv_rms_px']:.6f} px",
        f"- refined OpenCV RMS: {refined['opencv_rms_px']:.6f} px",
        f"- selected refinement round: {refined.get('selected_round', 0)}",
        f"- baseline computed RMS: {baseline['computed_reprojection_rms_px']:.6f} px",
        f"- refined computed RMS: {refined['computed_reprojection_rms_px']:.6f} px",
        f"- corner movement median: {movement['median_px']:.6f} px",
        f"- corner movement p95: {movement['p95_px']:.6f} px",
        "",
        "| round | accepted | rejected | RMS px | p95 view px | move cost ratio median | center std median px |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in result["refinement_rounds"]:
        lines.append(
            "| "
            + " | ".join(
                [
                    str(row["round"]),
                    str(row["accepted_corners"]),
                    str(row["rejected_corners"]),
                    f"{row['opencv_rms_px']:.6f}",
                    f"{row['computed_reprojection_p95_px']:.6f}",
                    format_optional(row.get("cost_ratio_median")),
                    format_optional(row.get("center_std_median_px")),
                ]
            )
            + " |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.6f}"


if __name__ == "__main__":
    raise SystemExit(main())
