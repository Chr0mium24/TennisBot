#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.workflows.board_warp_sensitivity import (  # noqa: E402
    apply_warp,
    board_warp_basis,
    true_warp_coefficients,
)
from tennisbotcv.calibration.workflows.charuco_rehearsal import (  # noqa: E402
    BoardConfig,
    RenderCondition,
    camera_matrix_from_fov,
    create_detector,
    generate_poses,
    make_camera_profile,
    percentile,
    rms,
)
from tennisbotcv.calibration.workflows.warped_board_image_rehearsal import (  # noqa: E402
    calibrate_variable_points,
    corner_truth_error_for_view,
    create_board_texture,
    estimate_warp_delta_variable,
    render_warped_board_image,
    summarize_calibration,
)


CALIBRATION_CRITERIA = (
    cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
    200,
    1e-12,
)


@dataclass
class JointState:
    camera_matrix: np.ndarray
    dist_coeffs: np.ndarray
    coeffs: np.ndarray
    rvecs: list[np.ndarray]
    tvecs: list[np.ndarray]


@dataclass(frozen=True)
class JointOptions:
    observation_sigma_px: float
    huber_delta_px: float
    warp_prior_mm: float
    max_warp_mm: float
    max_iterations: int
    finite_diff_step: float
    damping: float


@dataclass(frozen=True)
class ParameterLayout:
    scales: np.ndarray
    names: list[str]
    view_count: int


def main() -> int:
    return run_joint_board_bundle_adjustment(parse_args())


def run_joint_board_bundle_adjustment(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    image_dir = output_dir / "images"
    annotation_dir = output_dir / "annotations"
    if not args.no_images:
        image_dir.mkdir(parents=True, exist_ok=True)
        annotation_dir.mkdir(parents=True, exist_ok=True)

    result = run_rehearsal(args, output_dir, image_dir, annotation_dir)
    (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    write_summary(output_dir / "summary.md", result)
    print(f"valid_views={result['detection']['valid_views']}/{result['detection']['requested_views']}")
    print(f"flat_rms={result['flat_board']['rms_px']:.6f}px")
    print(f"sequential_rms={result['sequential_board']['rms_px']:.6f}px")
    print(f"joint_rms={result['joint_bundle_adjustment']['raw_reprojection_rms_px']:.6f}px")
    print(f"oracle_rms={result['oracle_true_board']['rms_px']:.6f}px")
    print(f"saved={output_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Image-level ChArUco rehearsal with joint camera/pose/board-shape bundle adjustment."
    )
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/joint_board_bundle")
    parser.add_argument("--profile", choices=["wide", "tele"], default="wide")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--num-views", type=int, default=18)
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
    parser.add_argument("--sequential-rounds", type=int, default=3)
    parser.add_argument("--joint-iterations", type=int, default=8)
    parser.add_argument("--observation-sigma-px", type=float, default=0.18)
    parser.add_argument("--huber-delta-px", type=float, default=1.0)
    parser.add_argument("--warp-prior-mm", type=float, default=8.0)
    parser.add_argument("--max-warp-mm", type=float, default=20.0)
    parser.add_argument("--finite-diff-step", type=float, default=1e-4)
    parser.add_argument("--damping", type=float, default=1e-3)
    parser.add_argument("--init", choices=["flat", "sequential"], default="sequential")
    parser.add_argument("--no-images", action="store_true")
    return parser.parse_args()


def run_rehearsal(
    args: argparse.Namespace,
    output_dir: Path,
    image_dir: Path,
    annotation_dir: Path,
) -> dict[str, Any]:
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
    true_coeffs = true_warp_coefficients(args.warp_mm)
    true_corners_3d = apply_warp(nominal_corners, basis, true_coeffs)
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

    all_ids: list[np.ndarray] = []
    all_corners: list[np.ndarray] = []
    used_pose_indices: list[int] = []
    per_view: list[dict[str, Any]] = []
    corner_truth_errors: list[float] = []

    for index, pose in enumerate(poses):
        image = render_warped_board_image(
            board_config=board_config,
            texture=texture,
            warp_coeffs=true_coeffs,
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
            all_ids.append(ids)
            all_corners.append(corners)
            used_pose_indices.append(index)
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
        raise RuntimeError(f"valid_views={len(all_corners)} < min_views={args.min_views}")

    image_size = (args.width, args.height)
    flat_calibration = calibrate_variable_points(
        nominal_corners,
        all_ids,
        all_corners,
        image_size,
        camera_matrix,
        np.zeros((5, 1), dtype=np.float64),
    )
    oracle_calibration = calibrate_variable_points(
        true_corners_3d,
        all_ids,
        all_corners,
        image_size,
        camera_matrix,
        dist_coeffs,
    )
    sequential_calibration, sequential_coeffs, sequential_history = run_sequential_compensation(
        nominal_points=nominal_corners,
        basis=basis,
        ids_list=all_ids,
        image_points=all_corners,
        image_size=image_size,
        initial=flat_calibration,
        true_coeffs=true_coeffs,
        truth_camera_matrix=camera_matrix,
        rounds=args.sequential_rounds,
    )

    joint_options = JointOptions(
        observation_sigma_px=args.observation_sigma_px,
        huber_delta_px=args.huber_delta_px,
        warp_prior_mm=args.warp_prior_mm,
        max_warp_mm=args.max_warp_mm,
        max_iterations=args.joint_iterations,
        finite_diff_step=args.finite_diff_step,
        damping=args.damping,
    )
    if args.init == "sequential":
        init_calibration = sequential_calibration
        init_coeffs = sequential_coeffs
    else:
        init_calibration = flat_calibration
        init_coeffs = np.zeros(basis.shape[1], dtype=np.float64)
    joint = run_joint_bundle_adjustment(
        nominal_points=nominal_corners,
        basis=basis,
        ids_list=all_ids,
        image_points=all_corners,
        initial=init_calibration,
        initial_coeffs=init_coeffs,
        true_coeffs=true_coeffs,
        truth_camera_matrix=camera_matrix,
        truth_dist_coeffs=dist_coeffs,
        image_size=image_size,
        options=joint_options,
    )

    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "profile": args.profile,
        "board": asdict(board_config),
        "image_size": [args.width, args.height],
        "condition": asdict(condition),
        "warp": {
            "warp_mm": args.warp_mm,
            "coeffs_m": true_coeffs.tolist(),
            "mesh_subdiv": args.mesh_subdiv,
        },
        "detection": {
            "valid_views": len(all_corners),
            "requested_views": len(poses),
            "used_pose_indices": used_pose_indices,
            "corner_truth_rms_px": rms(corner_truth_errors),
            "corner_truth_p95_px": percentile(corner_truth_errors, 95),
            "corner_truth_max_px": max(corner_truth_errors) if corner_truth_errors else None,
        },
        "flat_board": summarize_calibration(flat_calibration, camera_matrix),
        "sequential_board": summarize_calibration(sequential_calibration, camera_matrix)
        | {
            "estimated_coeffs_m": sequential_coeffs.tolist(),
            "coeff_error_mm_rms": coeff_error_mm(sequential_coeffs, true_coeffs),
            "rounds": sequential_history,
        },
        "oracle_true_board": summarize_calibration(oracle_calibration, camera_matrix),
        "joint_bundle_adjustment": joint,
        "per_view": per_view,
    }


def run_sequential_compensation(
    nominal_points: np.ndarray,
    basis: np.ndarray,
    ids_list: list[np.ndarray],
    image_points: list[np.ndarray],
    image_size: tuple[int, int],
    initial: tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]],
    true_coeffs: np.ndarray,
    truth_camera_matrix: np.ndarray,
    rounds: int,
) -> tuple[tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]], np.ndarray, list[dict[str, Any]]]:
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
        summary["coeff_error_mm_rms"] = coeff_error_mm(coeffs, true_coeffs)
        history.append(summary)
        if float(summary["rms_px"]) < best_rms:
            best = current
            best_coeffs = coeffs.copy()
            best_rms = float(summary["rms_px"])
    return best, best_coeffs, history


def run_joint_bundle_adjustment(
    nominal_points: np.ndarray,
    basis: np.ndarray,
    ids_list: list[np.ndarray],
    image_points: list[np.ndarray],
    initial: tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]],
    initial_coeffs: np.ndarray,
    true_coeffs: np.ndarray,
    truth_camera_matrix: np.ndarray,
    truth_dist_coeffs: np.ndarray,
    image_size: tuple[int, int],
    options: JointOptions,
) -> dict[str, Any]:
    _, camera_matrix, dist_coeffs, rvecs_tuple, tvecs_tuple = initial
    initial_state = JointState(
        camera_matrix=camera_matrix.astype(np.float64).copy(),
        dist_coeffs=normalize_dist_coeffs(dist_coeffs),
        coeffs=initial_coeffs.astype(np.float64).copy(),
        rvecs=[rvec.astype(np.float64).reshape(3, 1).copy() for rvec in rvecs_tuple],
        tvecs=[tvec.astype(np.float64).reshape(3, 1).copy() for tvec in tvecs_tuple],
    )
    layout = make_layout(initial_state)
    q = pack_state(initial_state, layout)
    history: list[dict[str, Any]] = []
    damping = options.damping

    for iteration in range(options.max_iterations):
        state = unpack_state(q, layout)
        base_residual = objective_residual(
            state,
            nominal_points,
            basis,
            ids_list,
            image_points,
            options,
            include_priors=True,
        )
        base_cost = 0.5 * float(base_residual @ base_residual)
        jacobian = finite_difference_jacobian(
            q,
            layout,
            nominal_points,
            basis,
            ids_list,
            image_points,
            options,
        )
        normal = jacobian.T @ jacobian
        gradient = jacobian.T @ base_residual
        diag = np.maximum(np.diag(normal), 1e-12)
        accepted = False
        step_norm = 0.0
        new_cost = base_cost
        for _ in range(8):
            try:
                delta = np.linalg.solve(normal + damping * np.diag(diag), -gradient)
            except np.linalg.LinAlgError:
                delta = np.linalg.lstsq(normal + damping * np.diag(diag), -gradient, rcond=None)[0]
            candidate = clamp_q(q + delta, layout, image_size, options)
            candidate_residual = objective_residual(
                unpack_state(candidate, layout),
                nominal_points,
                basis,
                ids_list,
                image_points,
                options,
                include_priors=True,
            )
            candidate_cost = 0.5 * float(candidate_residual @ candidate_residual)
            if candidate_cost < base_cost:
                q = candidate
                new_cost = candidate_cost
                step_norm = float(np.linalg.norm(delta))
                damping = max(damping * 0.35, 1e-9)
                accepted = True
                break
            damping = min(damping * 8.0, 1e12)
        raw = raw_projection_errors(unpack_state(q, layout), nominal_points, basis, ids_list, image_points)
        history.append(
            {
                "iteration": iteration + 1,
                "accepted": accepted,
                "cost": new_cost if accepted else base_cost,
                "raw_reprojection_rms_px": rms(raw),
                "raw_reprojection_p95_px": percentile(raw, 95),
                "step_norm": step_norm,
                "damping": damping,
            }
        )
        if not accepted or step_norm < 1e-7:
            break

    final_state = unpack_state(q, layout)
    final_raw_errors = raw_projection_errors(final_state, nominal_points, basis, ids_list, image_points)
    diagnostics = joint_diagnostics(
        q,
        layout,
        nominal_points,
        basis,
        ids_list,
        image_points,
        options,
    )
    return {
        "status": "ok",
        "init": {
            "estimated_coeffs_m": initial_coeffs.tolist(),
            "raw_reprojection_rms_px": rms(raw_projection_errors(initial_state, nominal_points, basis, ids_list, image_points)),
        },
        "raw_reprojection_rms_px": rms(final_raw_errors),
        "raw_reprojection_p95_px": percentile(final_raw_errors, 95),
        "raw_reprojection_max_px": max(final_raw_errors) if final_raw_errors else None,
        "camera_matrix": final_state.camera_matrix.tolist(),
        "dist_coeffs": final_state.dist_coeffs.reshape(-1).tolist(),
        "intrinsic_error": {
            "fx_px": float(final_state.camera_matrix[0, 0] - truth_camera_matrix[0, 0]),
            "fy_px": float(final_state.camera_matrix[1, 1] - truth_camera_matrix[1, 1]),
            "cx_px": float(final_state.camera_matrix[0, 2] - truth_camera_matrix[0, 2]),
            "cy_px": float(final_state.camera_matrix[1, 2] - truth_camera_matrix[1, 2]),
            "fx_rel": safe_div(final_state.camera_matrix[0, 0] - truth_camera_matrix[0, 0], truth_camera_matrix[0, 0]),
            "fy_rel": safe_div(final_state.camera_matrix[1, 1] - truth_camera_matrix[1, 1], truth_camera_matrix[1, 1]),
        },
        "distortion_error_l2": float(
            np.linalg.norm(final_state.dist_coeffs.reshape(-1) - normalize_dist_coeffs(truth_dist_coeffs).reshape(-1))
        ),
        "estimated_coeffs_m": final_state.coeffs.tolist(),
        "coeff_error_mm_rms": coeff_error_mm(final_state.coeffs, true_coeffs),
        "history": history,
        "diagnostics": diagnostics,
    }


def make_layout(state: JointState) -> ParameterLayout:
    scales: list[float] = []
    names: list[str] = []
    for name in ["fx", "fy", "cx", "cy"]:
        names.append(name)
        scales.append(1000.0)
    for name in ["k1", "k2", "p1", "p2", "k3"]:
        names.append(name)
        scales.append(1.0)
    for index in range(len(state.coeffs)):
        names.append(f"warp_c{index}")
        scales.append(0.001)
    for view_index in range(len(state.rvecs)):
        for axis in ["rx", "ry", "rz"]:
            names.append(f"view{view_index}_{axis}")
            scales.append(1.0)
        for axis in ["tx", "ty", "tz"]:
            names.append(f"view{view_index}_{axis}")
            scales.append(1.0)
    return ParameterLayout(scales=np.asarray(scales, dtype=np.float64), names=names, view_count=len(state.rvecs))


def pack_state(state: JointState, layout: ParameterLayout) -> np.ndarray:
    values: list[float] = [
        state.camera_matrix[0, 0],
        state.camera_matrix[1, 1],
        state.camera_matrix[0, 2],
        state.camera_matrix[1, 2],
        *state.dist_coeffs.reshape(-1).tolist(),
        *state.coeffs.tolist(),
    ]
    for rvec, tvec in zip(state.rvecs, state.tvecs):
        values.extend(rvec.reshape(3).tolist())
        values.extend(tvec.reshape(3).tolist())
    physical = np.asarray(values, dtype=np.float64)
    if len(physical) != len(layout.scales):
        raise ValueError(f"layout mismatch: {len(physical)} values for {len(layout.scales)} scales")
    return physical / layout.scales


def unpack_state(q: np.ndarray, layout: ParameterLayout) -> JointState:
    physical = q * layout.scales
    camera_matrix = np.eye(3, dtype=np.float64)
    camera_matrix[0, 0] = physical[0]
    camera_matrix[1, 1] = physical[1]
    camera_matrix[0, 2] = physical[2]
    camera_matrix[1, 2] = physical[3]
    dist_coeffs = physical[4:9].reshape(5, 1).astype(np.float64)
    coeffs = physical[9:13].astype(np.float64)
    rvecs: list[np.ndarray] = []
    tvecs: list[np.ndarray] = []
    offset = 13
    for _ in range(layout.view_count):
        rvecs.append(physical[offset : offset + 3].reshape(3, 1).astype(np.float64))
        offset += 3
        tvecs.append(physical[offset : offset + 3].reshape(3, 1).astype(np.float64))
        offset += 3
    return JointState(camera_matrix=camera_matrix, dist_coeffs=dist_coeffs, coeffs=coeffs, rvecs=rvecs, tvecs=tvecs)


def clamp_q(q: np.ndarray, layout: ParameterLayout, image_size: tuple[int, int], options: JointOptions) -> np.ndarray:
    state = unpack_state(q, layout)
    width, height = image_size
    state.camera_matrix[0, 0] = float(np.clip(state.camera_matrix[0, 0], 0.15 * width, 6.0 * width))
    state.camera_matrix[1, 1] = float(np.clip(state.camera_matrix[1, 1], 0.15 * height, 8.0 * height))
    state.camera_matrix[0, 2] = float(np.clip(state.camera_matrix[0, 2], -0.5 * width, 1.5 * width))
    state.camera_matrix[1, 2] = float(np.clip(state.camera_matrix[1, 2], -0.5 * height, 1.5 * height))
    state.dist_coeffs[:, 0] = np.clip(state.dist_coeffs[:, 0], -5.0, 5.0)
    state.coeffs = np.clip(state.coeffs, -options.max_warp_mm / 1000.0, options.max_warp_mm / 1000.0)
    for index, tvec in enumerate(state.tvecs):
        tvec = tvec.copy()
        tvec[2, 0] = float(np.clip(tvec[2, 0], 0.08, 5.0))
        state.tvecs[index] = tvec
    return pack_state(state, layout)


def finite_difference_jacobian(
    q: np.ndarray,
    layout: ParameterLayout,
    nominal_points: np.ndarray,
    basis: np.ndarray,
    ids_list: list[np.ndarray],
    image_points: list[np.ndarray],
    options: JointOptions,
) -> np.ndarray:
    base = objective_residual(
        unpack_state(q, layout),
        nominal_points,
        basis,
        ids_list,
        image_points,
        options,
        include_priors=True,
    )
    columns = []
    for index in range(len(q)):
        step = options.finite_diff_step
        trial = q.copy()
        trial[index] += step
        residual = objective_residual(
            unpack_state(trial, layout),
            nominal_points,
            basis,
            ids_list,
            image_points,
            options,
            include_priors=True,
        )
        columns.append((residual - base) / step)
    return np.column_stack(columns)


def objective_residual(
    state: JointState,
    nominal_points: np.ndarray,
    basis: np.ndarray,
    ids_list: list[np.ndarray],
    image_points: list[np.ndarray],
    options: JointOptions,
    include_priors: bool,
) -> np.ndarray:
    residual = np.asarray(raw_projection_residual(state, nominal_points, basis, ids_list, image_points), dtype=np.float64)
    residual /= max(options.observation_sigma_px, 1e-9)
    residual = pseudo_huber(residual, max(options.huber_delta_px / max(options.observation_sigma_px, 1e-9), 1e-9))
    if include_priors and options.warp_prior_mm > 0:
        prior_sigma_m = options.warp_prior_mm / 1000.0
        residual = np.concatenate([residual, state.coeffs / prior_sigma_m])
    return residual


def raw_projection_residual(
    state: JointState,
    nominal_points: np.ndarray,
    basis: np.ndarray,
    ids_list: list[np.ndarray],
    image_points: list[np.ndarray],
) -> list[float]:
    object_points = apply_warp(nominal_points, basis, state.coeffs)
    values: list[float] = []
    for ids, observed, rvec, tvec in zip(ids_list, image_points, state.rvecs, state.tvecs):
        selected = object_points[ids.reshape(-1).astype(int)]
        projected, _ = cv2.projectPoints(selected, rvec, tvec, state.camera_matrix, state.dist_coeffs)
        diff = projected.reshape(-1, 2) - observed.reshape(-1, 2)
        values.extend(diff.reshape(-1).astype(np.float64).tolist())
    return values


def raw_projection_errors(
    state: JointState,
    nominal_points: np.ndarray,
    basis: np.ndarray,
    ids_list: list[np.ndarray],
    image_points: list[np.ndarray],
) -> list[float]:
    object_points = apply_warp(nominal_points, basis, state.coeffs)
    errors: list[float] = []
    for ids, observed, rvec, tvec in zip(ids_list, image_points, state.rvecs, state.tvecs):
        selected = object_points[ids.reshape(-1).astype(int)]
        projected, _ = cv2.projectPoints(selected, rvec, tvec, state.camera_matrix, state.dist_coeffs)
        diff = projected.reshape(-1, 2) - observed.reshape(-1, 2)
        errors.extend(np.linalg.norm(diff, axis=1).astype(np.float64).tolist())
    return errors


def pseudo_huber(values: np.ndarray, delta: float) -> np.ndarray:
    scaled = values / delta
    magnitude = np.sqrt(2.0) * delta * np.sqrt(np.sqrt(1.0 + scaled * scaled) - 1.0)
    return np.sign(values) * magnitude


def joint_diagnostics(
    q: np.ndarray,
    layout: ParameterLayout,
    nominal_points: np.ndarray,
    basis: np.ndarray,
    ids_list: list[np.ndarray],
    image_points: list[np.ndarray],
    options: JointOptions,
) -> dict[str, Any]:
    residual = objective_residual(
        unpack_state(q, layout),
        nominal_points,
        basis,
        ids_list,
        image_points,
        options,
        include_priors=True,
    )
    jacobian = finite_difference_jacobian(
        q,
        layout,
        nominal_points,
        basis,
        ids_list,
        image_points,
        options,
    )
    singular_values = np.linalg.svd(jacobian, compute_uv=False)
    positive = singular_values[singular_values > 1e-10]
    condition_number = float(positive[0] / positive[-1]) if len(positive) else None
    normal = jacobian.T @ jacobian
    dof = max(1, len(residual) - len(q))
    sigma2 = float((residual @ residual) / dof)
    std_by_name: dict[str, float] = {}
    try:
        covariance_q = sigma2 * np.linalg.pinv(normal, rcond=1e-10)
        std_physical = np.sqrt(np.maximum(np.diag(covariance_q), 0.0)) * layout.scales
        for name, std in zip(layout.names[:13], std_physical[:13]):
            std_by_name[name] = float(std)
    except np.linalg.LinAlgError:
        std_by_name = {}
    return {
        "condition_number": condition_number,
        "singular_values_head": singular_values[:8].astype(float).tolist(),
        "singular_values_tail": singular_values[-8:].astype(float).tolist(),
        "dof": dof,
        "sigma2": sigma2,
        "std_physical_first_parameters": std_by_name,
    }


def normalize_dist_coeffs(dist_coeffs: np.ndarray) -> np.ndarray:
    flat = np.asarray(dist_coeffs, dtype=np.float64).reshape(-1)
    normalized = np.zeros(5, dtype=np.float64)
    count = min(5, len(flat))
    normalized[:count] = flat[:count]
    return normalized.reshape(5, 1)


def coeff_error_mm(coeffs: np.ndarray, true_coeffs: np.ndarray) -> float:
    return float(np.sqrt(np.mean((coeffs - true_coeffs) ** 2)) * 1000.0)


def safe_div(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return float(numerator / denominator)


def write_summary(path: Path, result: dict[str, Any]) -> None:
    flat = result["flat_board"]
    seq = result["sequential_board"]
    joint = result["joint_bundle_adjustment"]
    oracle = result["oracle_true_board"]
    diag = joint["diagnostics"]
    lines = [
        "# Joint Board Bundle Adjustment",
        "",
        f"- valid views: {result['detection']['valid_views']}/{result['detection']['requested_views']}",
        f"- detected corner truth RMS: {result['detection']['corner_truth_rms_px']:.6f} px",
        f"- detected corner truth p95: {result['detection']['corner_truth_p95_px']:.6f} px",
        f"- flat-board RMS: {flat['rms_px']:.6f} px",
        f"- sequential board-shape RMS: {seq['rms_px']:.6f} px",
        f"- joint raw reprojection RMS: {joint['raw_reprojection_rms_px']:.6f} px",
        f"- oracle true-board RMS: {oracle['rms_px']:.6f} px",
        f"- flat fx error: {flat['fx_rel_error']:.6%}",
        f"- sequential fx error: {seq['fx_rel_error']:.6%}",
        f"- joint fx error: {joint['intrinsic_error']['fx_rel']:.6%}",
        f"- sequential warp coeff RMS error: {seq['coeff_error_mm_rms']:.6f} mm",
        f"- joint warp coeff RMS error: {joint['coeff_error_mm_rms']:.6f} mm",
        f"- joint condition number: {diag['condition_number']:.6e}" if diag["condition_number"] is not None else "- joint condition number: n/a",
        "",
        "## Joint Iterations",
        "",
        "| iter | accepted | cost | raw RMS px | raw p95 px | step | damping |",
        "|---:|:---:|---:|---:|---:|---:|---:|",
    ]
    for item in joint["history"]:
        lines.append(
            "| "
            + " | ".join(
                [
                    str(item["iteration"]),
                    "yes" if item["accepted"] else "no",
                    f"{item['cost']:.6e}",
                    f"{item['raw_reprojection_rms_px']:.6f}",
                    f"{item['raw_reprojection_p95_px']:.6f}",
                    f"{item['step_norm']:.6e}",
                    f"{item['damping']:.6e}",
                ]
            )
            + " |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
