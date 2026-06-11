#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import itertools
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.workflows.charuco_rehearsal import (  # noqa: E402
    BoardConfig,
    camera_matrix_from_fov,
    generate_poses,
    make_camera_profile,
    percentile,
    rms,
)


CRITERIA = (
    cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
    200,
    1e-12,
)


@dataclass(frozen=True)
class WarpScenario:
    warp_mm: float
    print_xy_sigma_mm: float
    noise_px: float
    radial_bias_px: float
    outlier_views: int


@dataclass(frozen=True)
class PoseProfile:
    name: str


def main() -> int:
    return run_board_warp_sensitivity(parse_args())


def run_board_warp_sensitivity(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)
    pose_profile, camera_matrix, dist_coeffs, image_size = resolve_camera_setup(args)
    board_config = BoardConfig(
        squares_x=args.squares_x,
        squares_y=args.squares_y,
        square_length_m=args.square_length,
        marker_length_m=args.marker_length,
        dictionary=args.dictionary,
    )
    board = create_board(board_config)
    nominal_points = board.getChessboardCorners().astype(np.float64)
    basis = board_warp_basis(nominal_points)
    poses = generate_poses(
        board=board,
        board_config=board_config,
        camera_matrix=camera_matrix,
        dist_coeffs=dist_coeffs,
        image_size=image_size,
        count=args.num_views,
        rng=rng,
        profile_name=pose_profile.name,
    )

    if args.sensitivity == "none":
        scenario = WarpScenario(
            warp_mm=args.warp_mm,
            print_xy_sigma_mm=args.print_xy_sigma_mm,
            noise_px=args.noise_px,
            radial_bias_px=args.radial_bias_px,
            outlier_views=args.outlier_views,
        )
        result = run_scenario(
            scenario=scenario,
            nominal_points=nominal_points,
            basis=basis,
            poses=poses,
            camera_matrix=camera_matrix,
            dist_coeffs=dist_coeffs,
            image_size=image_size,
            rng=np.random.default_rng(args.seed + 1),
            compensation_rounds=args.compensation_rounds,
        )
        write_single_summary(output_dir / "summary.md", result)
        (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    else:
        scenarios = make_scenarios(args.sensitivity)
        results = []
        for index, scenario in enumerate(scenarios, start=1):
            print(
                f"[{index}/{len(scenarios)}] warp={scenario.warp_mm}mm "
                f"noise={scenario.noise_px}px radial_bias={scenario.radial_bias_px}px outliers={scenario.outlier_views}",
                flush=True,
            )
            result = run_scenario(
                scenario=scenario,
                nominal_points=nominal_points,
                basis=basis,
                poses=poses,
                camera_matrix=camera_matrix,
                dist_coeffs=dist_coeffs,
                image_size=image_size,
                rng=np.random.default_rng(args.seed + 1000 + index),
                compensation_rounds=args.compensation_rounds,
            )
            results.append(result)
        write_sensitivity_summary(output_dir / "summary.md", results)
        (output_dir / "sensitivity_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"saved={output_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sensitivity study for non-flat calibration boards and geometric compensation."
    )
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/board_warp_sensitivity")
    parser.add_argument("--profile", choices=["real_cam1", "real_cam2", "wide", "tele"], default="real_cam1")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--num-views", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20260609)
    parser.add_argument("--squares-x", type=int, default=7)
    parser.add_argument("--squares-y", type=int, default=5)
    parser.add_argument("--square-length", type=float, default=0.0587)
    parser.add_argument("--marker-length", type=float, default=0.044025)
    parser.add_argument("--dictionary", default="DICT_4X4_50")
    parser.add_argument("--warp-mm", type=float, default=3.0)
    parser.add_argument("--print-xy-sigma-mm", type=float, default=0.25)
    parser.add_argument("--noise-px", type=float, default=0.1)
    parser.add_argument("--radial-bias-px", type=float, default=0.25)
    parser.add_argument("--outlier-views", type=int, default=1)
    parser.add_argument("--compensation-rounds", type=int, default=3)
    parser.add_argument("--sensitivity", choices=["none", "fast", "full"], default="fast")
    return parser.parse_args()


def resolve_camera_setup(args: argparse.Namespace) -> tuple[PoseProfile, np.ndarray, np.ndarray, tuple[int, int]]:
    if args.profile == "real_cam1":
        return (
            PoseProfile("tele"),
            np.asarray(
                [[5149.2009592806135, 0.0, 1876.334919884401], [0.0, 5132.893675964445, 1228.2790292299974], [0.0, 0.0, 1.0]],
                dtype=np.float64,
            ),
            np.asarray([-0.25060320758431315, 0.5968363110294425, -0.00036822219122711555, 0.00022067940562100143, -1.334870238573566], dtype=np.float64).reshape(-1, 1),
            (3840, 2160),
        )
    if args.profile == "real_cam2":
        return (
            PoseProfile("wide"),
            np.asarray(
                [[2066.1714694199736, 0.0, 1951.6927035085303], [0.0, 2055.5728547245158, 1124.3324578186848], [0.0, 0.0, 1.0]],
                dtype=np.float64,
            ),
            np.asarray([-0.3649401438019337, 0.13994162299385496, -0.00031330991002638466, -0.000011664935430156905, 0.024756967959401983], dtype=np.float64).reshape(-1, 1),
            (3840, 2160),
        )
    profile = make_camera_profile(args.profile, args.width, args.height)
    return (
        PoseProfile(profile.name),
        camera_matrix_from_fov(profile),
        np.asarray(profile.dist_coeffs, dtype=np.float64).reshape(-1, 1),
        (args.width, args.height),
    )


def create_board(board_config: BoardConfig) -> cv2.aruco.CharucoBoard:
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, board_config.dictionary))
    return cv2.aruco.CharucoBoard(
        (board_config.squares_x, board_config.squares_y),
        board_config.square_length_m,
        board_config.marker_length_m,
        dictionary,
    )


def make_scenarios(mode: str) -> list[WarpScenario]:
    if mode == "fast":
        warp_values = [0.0, 1.0, 3.0, 6.0]
        print_values = [0.0, 0.3]
        noise_values = [0.03, 0.15]
        radial_bias_values = [0.0, 0.35]
        outlier_values = [0, 1]
    else:
        warp_values = [0.0, 0.5, 1.0, 3.0, 6.0, 10.0]
        print_values = [0.0, 0.1, 0.3, 0.6]
        noise_values = [0.01, 0.05, 0.15, 0.35]
        radial_bias_values = [0.0, 0.2, 0.5, 1.0]
        outlier_values = [0, 1, 3]
    return [
        WarpScenario(warp_mm=warp, print_xy_sigma_mm=print_xy, noise_px=noise, radial_bias_px=bias, outlier_views=outliers)
        for warp, print_xy, noise, bias, outliers in itertools.product(
            warp_values,
            print_values,
            noise_values,
            radial_bias_values,
            outlier_values,
        )
    ]


def run_scenario(
    scenario: WarpScenario,
    nominal_points: np.ndarray,
    basis: np.ndarray,
    poses: list[dict[str, np.ndarray]],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    image_size: tuple[int, int],
    rng: np.random.Generator,
    compensation_rounds: int,
) -> dict[str, Any]:
    true_coeffs = true_warp_coefficients(scenario.warp_mm)
    true_points = apply_print_error(
        apply_warp(nominal_points, basis, true_coeffs),
        scenario.print_xy_sigma_mm,
        rng,
    )
    image_points = simulate_observations(
        object_points=true_points,
        poses=poses,
        camera_matrix=camera_matrix,
        dist_coeffs=dist_coeffs,
        image_size=image_size,
        scenario=scenario,
        rng=rng,
    )
    nominal_object_points = [nominal_points.astype(np.float32) for _ in image_points]
    warped_truth_object_points = [true_points.astype(np.float32) for _ in image_points]

    flat = calibrate_points(
        object_points=nominal_object_points,
        image_points=image_points,
        image_size=image_size,
        camera_matrix_guess=camera_matrix,
        dist_guess=np.zeros((5, 1), dtype=np.float64),
    )
    oracle = calibrate_points(
        object_points=warped_truth_object_points,
        image_points=image_points,
        image_size=image_size,
        camera_matrix_guess=camera_matrix,
        dist_guess=dist_coeffs,
    )
    compensated = compensate_board_warp(
        nominal_points=nominal_points,
        basis=basis,
        image_points=image_points,
        image_size=image_size,
        initial=flat,
        true_coeffs=true_coeffs,
        camera_matrix_truth=camera_matrix,
        compensation_rounds=compensation_rounds,
    )

    return {
        "scenario": {
            "warp_mm": scenario.warp_mm,
            "print_xy_sigma_mm": scenario.print_xy_sigma_mm,
            "noise_px": scenario.noise_px,
            "radial_bias_px": scenario.radial_bias_px,
            "outlier_views": scenario.outlier_views,
        },
        "truth": {
            "warp_coeffs_m": true_coeffs.tolist(),
            "camera_matrix": camera_matrix.tolist(),
            "dist_coeffs": dist_coeffs.reshape(-1).tolist(),
        },
        "flat_board": summarize_calibration(flat, camera_matrix),
        "oracle_true_board": summarize_calibration(oracle, camera_matrix),
        "compensated_board": compensated,
    }


def true_warp_coefficients(warp_mm: float) -> np.ndarray:
    amplitude = warp_mm / 1000.0
    return np.asarray(
        [
            amplitude,
            0.55 * amplitude,
            -0.35 * amplitude,
            0.25 * amplitude,
        ],
        dtype=np.float64,
    )


def board_warp_basis(points: np.ndarray) -> np.ndarray:
    xy = points[:, :2]
    center = np.mean(xy, axis=0)
    span = np.ptp(xy, axis=0)
    span = np.where(span == 0, 1.0, span)
    normalized = 2.0 * (xy - center) / span
    x = normalized[:, 0]
    y = normalized[:, 1]
    columns = [
        x * x + y * y,
        x * x - y * y,
        x * y,
        x * x * y - x * y * y,
    ]
    basis = np.column_stack(columns).astype(np.float64)
    basis -= np.mean(basis, axis=0, keepdims=True)
    return basis


def apply_warp(points: np.ndarray, basis: np.ndarray, coeffs: np.ndarray) -> np.ndarray:
    warped = points.copy().astype(np.float64)
    warped[:, 2] += basis @ coeffs
    return warped


def apply_print_error(points: np.ndarray, print_xy_sigma_mm: float, rng: np.random.Generator) -> np.ndarray:
    printed = points.copy().astype(np.float64)
    if print_xy_sigma_mm > 0:
        printed[:, :2] += rng.normal(0.0, print_xy_sigma_mm / 1000.0, size=printed[:, :2].shape)
    return printed


def simulate_observations(
    object_points: np.ndarray,
    poses: list[dict[str, np.ndarray]],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    image_size: tuple[int, int],
    scenario: WarpScenario,
    rng: np.random.Generator,
) -> list[np.ndarray]:
    width, height = image_size
    center = np.asarray([(width - 1.0) / 2.0, (height - 1.0) / 2.0], dtype=np.float64)
    radius_scale = math.hypot(width / 2.0, height / 2.0)
    outlier_indices = set(rng.choice(len(poses), size=min(scenario.outlier_views, len(poses)), replace=False).tolist())
    observations: list[np.ndarray] = []
    for index, pose in enumerate(poses):
        projected, _ = cv2.projectPoints(
            object_points,
            pose["rvec"],
            pose["tvec"],
            camera_matrix,
            dist_coeffs,
        )
        points = projected.reshape(-1, 2).astype(np.float64)
        rel = points - center
        radius = np.linalg.norm(rel, axis=1)
        direction = rel / np.maximum(radius[:, None], 1e-9)
        radial = (radius / radius_scale) ** 2
        points += direction * radial[:, None] * scenario.radial_bias_px
        if scenario.noise_px > 0:
            points += rng.normal(0.0, scenario.noise_px, size=points.shape)
        if index in outlier_indices:
            points += rng.normal(0.0, max(0.5, 3.0 * scenario.noise_px + 0.4), size=points.shape)
        observations.append(points.astype(np.float32))
    return observations


def calibrate_points(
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
        criteria=CRITERIA,
    )


def compensate_board_warp(
    nominal_points: np.ndarray,
    basis: np.ndarray,
    image_points: list[np.ndarray],
    image_size: tuple[int, int],
    initial: tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]],
    true_coeffs: np.ndarray,
    camera_matrix_truth: np.ndarray,
    compensation_rounds: int,
) -> dict[str, Any]:
    coeffs = np.zeros(basis.shape[1], dtype=np.float64)
    current = initial
    best = initial
    best_rms = float(initial[0])
    rounds: list[dict[str, Any]] = []
    status = "ok"
    for round_index in range(compensation_rounds):
        _, camera_matrix, dist_coeffs, rvecs, tvecs = current
        delta = estimate_warp_delta(
            nominal_points=nominal_points,
            basis=basis,
            coeffs=coeffs,
            image_points=image_points,
            camera_matrix=camera_matrix,
            dist_coeffs=dist_coeffs,
            rvecs=rvecs,
            tvecs=tvecs,
        )
        coeffs += delta
        coeffs = np.clip(coeffs, -0.02, 0.02)
        warped_points = apply_warp(nominal_points, basis, coeffs)
        try:
            current = calibrate_points(
                object_points=[warped_points.astype(np.float32) for _ in image_points],
                image_points=image_points,
                image_size=image_size,
                camera_matrix_guess=camera_matrix,
                dist_guess=dist_coeffs,
            )
        except cv2.error as exc:
            status = f"blocked: {str(exc).splitlines()[0]}"
            break
        summary = summarize_calibration(current, camera_matrix_truth)
        summary["round"] = round_index + 1
        summary["estimated_coeffs_m"] = coeffs.tolist()
        summary["coeff_error_mm_rms"] = float(np.sqrt(np.mean((coeffs - true_coeffs) ** 2)) * 1000.0)
        rounds.append(summary)
        if float(summary["rms_px"]) < best_rms:
            best = current
            best_rms = float(summary["rms_px"])
    current = best
    output = summarize_calibration(current, camera_matrix_truth)
    output["status"] = status
    output["estimated_coeffs_m"] = coeffs.tolist()
    output["coeff_error_mm_rms"] = float(np.sqrt(np.mean((coeffs - true_coeffs) ** 2)) * 1000.0)
    output["rounds"] = rounds
    return output


def estimate_warp_delta(
    nominal_points: np.ndarray,
    basis: np.ndarray,
    coeffs: np.ndarray,
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: tuple[np.ndarray, ...],
    tvecs: tuple[np.ndarray, ...],
) -> np.ndarray:
    base_residual = projection_residual(
        nominal_points=nominal_points,
        basis=basis,
        coeffs=coeffs,
        image_points=image_points,
        camera_matrix=camera_matrix,
        dist_coeffs=dist_coeffs,
        rvecs=rvecs,
        tvecs=tvecs,
    )
    step = 2e-5
    columns = []
    for index in range(len(coeffs)):
        trial = coeffs.copy()
        trial[index] += step
        trial_residual = projection_residual(
            nominal_points=nominal_points,
            basis=basis,
            coeffs=trial,
            image_points=image_points,
            camera_matrix=camera_matrix,
            dist_coeffs=dist_coeffs,
            rvecs=rvecs,
            tvecs=tvecs,
        )
        columns.append((trial_residual - base_residual) / step)
    jacobian = np.column_stack(columns)
    damping = 1e-5 * np.eye(jacobian.shape[1], dtype=np.float64)
    try:
        delta = np.linalg.solve(jacobian.T @ jacobian + damping, -jacobian.T @ base_residual)
    except np.linalg.LinAlgError:
        return np.zeros_like(coeffs)
    return np.clip(delta, -0.01, 0.01)


def projection_residual(
    nominal_points: np.ndarray,
    basis: np.ndarray,
    coeffs: np.ndarray,
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: tuple[np.ndarray, ...],
    tvecs: tuple[np.ndarray, ...],
) -> np.ndarray:
    object_points = apply_warp(nominal_points, basis, coeffs)
    residuals = []
    for image, rvec, tvec in zip(image_points, rvecs, tvecs):
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        residuals.append((projected.reshape(-1, 2) - image.reshape(-1, 2)).reshape(-1))
    return np.concatenate(residuals).astype(np.float64)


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


def write_single_summary(path: Path, result: dict[str, Any]) -> None:
    scenario = result["scenario"]
    flat = result["flat_board"]
    compensated = result["compensated_board"]
    oracle = result["oracle_true_board"]
    lines = [
        "# Board Warp Sensitivity Result",
        "",
        f"- scenario: warp={scenario['warp_mm']}mm print_xy={scenario['print_xy_sigma_mm']}mm noise={scenario['noise_px']}px "
        f"radial_bias={scenario['radial_bias_px']}px outliers={scenario['outlier_views']}",
        f"- flat board RMS: {flat['rms_px']:.6f} px",
        f"- compensated RMS: {compensated['rms_px']:.6f} px",
        f"- oracle true-board RMS: {oracle['rms_px']:.6f} px",
        f"- flat fx error: {flat['fx_rel_error']:.6%}",
        f"- compensated fx error: {compensated['fx_rel_error']:.6%}",
        f"- warp coefficient RMS error: {compensated['coeff_error_mm_rms']:.6f} mm",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_sensitivity_summary(path: Path, results: list[dict[str, Any]]) -> None:
    lines = [
        "# Board Warp Sensitivity Summary",
        "",
        "| warp mm | print xy mm | noise px | radial bias px | outliers | flat RMS | compensated RMS | oracle RMS | flat fx err | comp fx err | coeff err mm |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for result in results:
        scenario = result["scenario"]
        flat = result["flat_board"]
        comp = result["compensated_board"]
        oracle = result["oracle_true_board"]
        lines.append(
            "| "
            + " | ".join(
                [
                    f"{scenario['warp_mm']:.1f}",
                    f"{scenario['print_xy_sigma_mm']:.2f}",
                    f"{scenario['noise_px']:.2f}",
                    f"{scenario['radial_bias_px']:.2f}",
                    str(scenario["outlier_views"]),
                    f"{flat['rms_px']:.5f}",
                    f"{comp['rms_px']:.5f}",
                    f"{oracle['rms_px']:.5f}",
                    f"{100.0 * flat['fx_rel_error']:.4f}%",
                    f"{100.0 * comp['fx_rel_error']:.4f}%",
                    f"{comp['coeff_error_mm_rms']:.4f}",
                ]
            )
            + " |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def safe_div(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return float(numerator / denominator)


if __name__ == "__main__":
    raise SystemExit(main())
