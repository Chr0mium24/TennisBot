#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.simulation import camera_matrix_from_fov, make_camera_profile
from tennisbotcv.calibration.workflows.circle_grid_rehearsal import (
    CircleGridConfig,
    board_size,
    circle_object_points,
)
from tennisbotcv.calibration.workflows.phase_grid_reprojection_rehearsal import evaluate_observations


@dataclass(frozen=True)
class PoseScenario:
    name: str
    distance_range_m: tuple[float, float]
    offset_scale: float
    y_offset_scale: float
    yaw_range_deg: tuple[float, float]
    pitch_range_deg: tuple[float, float]
    roll_range_deg: tuple[float, float]
    edge_bias: float


def main() -> int:
    return run_pose_coverage_sensitivity(parse_args())


def run_pose_coverage_sensitivity(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    result = run_sensitivity(args)
    (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    write_summary(output_dir / "summary.md", result)
    print(f"saved={output_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Compare camera-calibration pose coverage using synthetic projected control points and "
            "stability diagnostics: RMS, parameter standard deviations, correlations, and condition number."
        )
    )
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/pose_coverage_sensitivity")
    parser.add_argument("--profile", choices=["wide", "tele"], default="wide")
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--height", type=int, default=540)
    parser.add_argument("--cols", type=int, default=6)
    parser.add_argument("--rows", type=int, default=4)
    parser.add_argument("--spacing", type=float, default=0.052)
    parser.add_argument("--margin", type=float, default=0.04)
    parser.add_argument("--num-views", type=int, default=12)
    parser.add_argument("--seed", type=int, default=20260610)
    parser.add_argument("--noise-px", type=float, default=0.004)
    parser.add_argument("--scenario", choices=["all", "fronto_parallel", "default_like", "wide_tilt", "edge_coverage", "mixed_depth_tilt"], default="all")
    return parser.parse_args()


def run_sensitivity(args: argparse.Namespace) -> dict[str, Any]:
    rng = np.random.default_rng(args.seed)
    profile = make_camera_profile(args.profile, args.width, args.height)
    camera_matrix_truth = camera_matrix_from_fov(profile)
    dist_coeffs_truth = np.asarray(profile.dist_coeffs, dtype=np.float64).reshape(-1, 1)
    grid_config = CircleGridConfig(
        cols=args.cols,
        rows=args.rows,
        spacing_m=args.spacing,
        radius_m=0.015,
        margin_m=args.margin,
        texture_pitch_px=100,
        print_edge_blur_px=0.0,
    )
    object_points = circle_object_points(grid_config)
    scenario_defs = make_scenarios(args.profile)
    if args.scenario != "all":
        scenario_defs = [scenario for scenario in scenario_defs if scenario.name == args.scenario]
    results = []
    for scenario in scenario_defs:
        print(f"scenario={scenario.name}", flush=True)
        scenario_rng = np.random.default_rng(int(rng.integers(0, 2**31 - 1)))
        poses = generate_pose_family(
            scenario=scenario,
            grid_config=grid_config,
            object_points=object_points,
            camera_matrix=camera_matrix_truth,
            dist_coeffs=dist_coeffs_truth,
            image_size=(args.width, args.height),
            count=args.num_views,
            rng=scenario_rng,
        )
        truth_points = [
            cv2.projectPoints(object_points, pose["rvec"], pose["tvec"], camera_matrix_truth, dist_coeffs_truth)[0]
            .reshape(-1, 2)
            .astype(np.float64)
            for pose in poses
        ]
        noisy_points = [
            points + scenario_rng.normal(0.0, args.noise_px, size=points.shape)
            for points in truth_points
        ]
        evaluation = evaluate_observations(
            name=scenario.name,
            object_points=object_points,
            image_points=noisy_points,
            truth_points=truth_points,
            camera_matrix_truth=camera_matrix_truth,
            image_size=(args.width, args.height),
        )
        evaluation.pop("calibration_raw", None)
        results.append(
            {
                "scenario": asdict(scenario),
                "pose_coverage": summarize_pose_coverage(poses, truth_points, (args.width, args.height)),
                "method": evaluation,
            }
        )
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready",
        "run_config": {
            "profile": args.profile,
            "width": args.width,
            "height": args.height,
            "cols": args.cols,
            "rows": args.rows,
            "spacing_m": args.spacing,
            "margin_m": args.margin,
            "num_views": args.num_views,
            "seed": args.seed,
            "noise_px": args.noise_px,
        },
        "truth": {
            "camera_matrix": camera_matrix_truth.tolist(),
            "dist_coeffs": dist_coeffs_truth.reshape(-1).tolist(),
        },
        "results": results,
    }


def make_scenarios(profile: str) -> list[PoseScenario]:
    if profile == "tele":
        return [
            PoseScenario("fronto_parallel", (1.4, 2.4), 0.04, 0.03, (-4, 4), (-4, 4), (-3, 3), 0.0),
            PoseScenario("default_like", (1.0, 2.6), 0.12, 0.08, (-34, 34), (-28, 28), (-12, 12), 0.15),
            PoseScenario("wide_tilt", (0.9, 2.8), 0.18, 0.12, (-48, 48), (-40, 40), (-18, 18), 0.25),
            PoseScenario("edge_coverage", (1.0, 2.8), 0.20, 0.14, (-42, 42), (-34, 34), (-18, 18), 0.8),
            PoseScenario("mixed_depth_tilt", (0.8, 3.2), 0.16, 0.12, (-55, 55), (-45, 45), (-20, 20), 0.45),
        ]
    return [
        PoseScenario("fronto_parallel", (0.85, 1.45), 0.05, 0.04, (-4, 4), (-4, 4), (-3, 3), 0.0),
        PoseScenario("default_like", (0.65, 1.65), 0.22, 0.15, (-34, 34), (-28, 28), (-12, 12), 0.15),
        PoseScenario("wide_tilt", (0.55, 1.85), 0.28, 0.20, (-50, 50), (-42, 42), (-18, 18), 0.25),
        PoseScenario("edge_coverage", (0.60, 1.90), 0.32, 0.22, (-44, 44), (-36, 36), (-18, 18), 0.85),
        PoseScenario("mixed_depth_tilt", (0.50, 2.10), 0.26, 0.20, (-58, 58), (-48, 48), (-22, 22), 0.45),
    ]


def generate_pose_family(
    scenario: PoseScenario,
    grid_config: CircleGridConfig,
    object_points: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    image_size: tuple[int, int],
    count: int,
    rng: np.random.Generator,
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
    attempts = 0
    while len(poses) < count and attempts < count * 500:
        attempts += 1
        z = float(rng.uniform(*scenario.distance_range_m))
        x_scale = biased_uniform(-scenario.offset_scale, scenario.offset_scale, scenario.edge_bias, rng)
        y_scale = biased_uniform(-scenario.y_offset_scale, scenario.y_offset_scale, scenario.edge_bias, rng)
        center = np.array([[x_scale * z], [y_scale * z], [z]], dtype=np.float64)
        pitch = math.radians(float(rng.uniform(*scenario.pitch_range_deg)))
        yaw = math.radians(float(rng.uniform(*scenario.yaw_range_deg)))
        roll = math.radians(float(rng.uniform(*scenario.roll_range_deg)))
        rotation = euler_to_rotation(pitch, yaw, roll)
        tvec = center - rotation @ board_center
        rvec, _ = cv2.Rodrigues(rotation)
        projected_outer, _ = cv2.projectPoints(outer_points, rvec, tvec, camera_matrix, dist_coeffs)
        projected_centers, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        if not pose_is_usable(projected_outer.reshape(-1, 2), projected_centers.reshape(-1, 2), width, height):
            continue
        poses.append({"rvec": rvec.astype(np.float64), "tvec": tvec.astype(np.float64)})
    if len(poses) < count:
        raise RuntimeError(f"Only generated {len(poses)} usable poses for scenario {scenario.name}.")
    return poses


def biased_uniform(low: float, high: float, edge_bias: float, rng: np.random.Generator) -> float:
    if edge_bias <= 0.0:
        return float(rng.uniform(low, high))
    sign = -1.0 if rng.random() < 0.5 else 1.0
    magnitude = float(rng.beta(1.0, max(1e-6, 1.0 - min(edge_bias, 0.95))))
    value = sign * magnitude * max(abs(low), abs(high))
    return float(np.clip(value, low, high))


def euler_to_rotation(pitch: float, yaw: float, roll: float) -> np.ndarray:
    cp, sp = math.cos(pitch), math.sin(pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)
    cr, sr = math.cos(roll), math.sin(roll)
    rx = np.array([[1.0, 0.0, 0.0], [0.0, cp, -sp], [0.0, sp, cp]], dtype=np.float64)
    ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
    rz = np.array([[cr, -sr, 0.0], [sr, cr, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    return rz @ ry @ rx


def pose_is_usable(outer: np.ndarray, centers: np.ndarray, width: int, height: int) -> bool:
    if np.any(~np.isfinite(outer)) or np.any(~np.isfinite(centers)):
        return False
    margin = 8.0
    if np.min(outer[:, 0]) < margin or np.max(outer[:, 0]) > width - margin:
        return False
    if np.min(outer[:, 1]) < margin or np.max(outer[:, 1]) > height - margin:
        return False
    inside = (
        (centers[:, 0] >= margin)
        & (centers[:, 0] <= width - margin)
        & (centers[:, 1] >= margin)
        & (centers[:, 1] <= height - margin)
    )
    return bool(np.count_nonzero(inside) >= 0.9 * len(centers))


def summarize_pose_coverage(
    poses: list[dict[str, np.ndarray]],
    truth_points: list[np.ndarray],
    image_size: tuple[int, int],
) -> dict[str, Any]:
    width, height = image_size
    yaws = []
    pitches = []
    rolls = []
    depths = []
    normalized_centers = []
    area_fracs = []
    for pose, points in zip(poses, truth_points):
        rotation, _ = cv2.Rodrigues(pose["rvec"])
        pitch, yaw, roll = rotation_to_euler(rotation)
        pitches.append(math.degrees(pitch))
        yaws.append(math.degrees(yaw))
        rolls.append(math.degrees(roll))
        depths.append(float(pose["tvec"].reshape(-1)[2]))
        center = np.mean(points, axis=0)
        normalized_centers.append(
            [
                float((center[0] - 0.5 * width) / width),
                float((center[1] - 0.5 * height) / height),
            ]
        )
        x_span = float(np.max(points[:, 0]) - np.min(points[:, 0]))
        y_span = float(np.max(points[:, 1]) - np.min(points[:, 1]))
        area_fracs.append((x_span * y_span) / float(width * height))
    center_array = np.asarray(normalized_centers, dtype=np.float64)
    return {
        "yaw_span_deg": float(np.max(yaws) - np.min(yaws)),
        "pitch_span_deg": float(np.max(pitches) - np.min(pitches)),
        "roll_span_deg": float(np.max(rolls) - np.min(rolls)),
        "depth_span_m": float(np.max(depths) - np.min(depths)),
        "mean_area_fraction": float(np.mean(area_fracs)),
        "image_center_spread_px": float(np.sqrt(np.mean(np.sum((center_array * np.asarray([width, height])) ** 2, axis=1)))),
    }


def rotation_to_euler(rotation: np.ndarray) -> tuple[float, float, float]:
    sy = math.sqrt(rotation[0, 0] * rotation[0, 0] + rotation[1, 0] * rotation[1, 0])
    singular = sy < 1e-8
    if not singular:
        pitch = math.atan2(rotation[2, 1], rotation[2, 2])
        yaw = math.atan2(-rotation[2, 0], sy)
        roll = math.atan2(rotation[1, 0], rotation[0, 0])
    else:
        pitch = math.atan2(-rotation[1, 2], rotation[1, 1])
        yaw = math.atan2(-rotation[2, 0], sy)
        roll = 0.0
    return pitch, yaw, roll


def write_summary(path: Path, result: dict[str, Any]) -> None:
    lines = [
        "# Pose Coverage Sensitivity",
        "",
        f"- status: {result['status']}",
        f"- profile: {result['run_config']['profile']}",
        f"- views per scenario: {result['run_config']['num_views']}",
        f"- synthetic observation noise: {result['run_config']['noise_px']:.4f} px",
        "",
        "| scenario | center RMS px | calib RMS px | fx err | fx std px | condition | max corr | max view RMS | yaw span | pitch span | area frac |",
        "|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|",
    ]
    for row in result["results"]:
        method = row["method"]
        calibration = method["calibration"]
        stability = calibration["stability"]
        coverage = row["pose_coverage"]
        corr_pair = stability["max_intrinsic_correlation_pair"]
        corr_label = (
            f"{format_optional(stability['max_intrinsic_abs_correlation'])} ({'/'.join(corr_pair)})"
            if corr_pair is not None
            else "nan"
        )
        lines.append(
            "| "
            + " | ".join(
                [
                    row["scenario"]["name"],
                    format_optional(method["center_truth_rms_px"]),
                    format_optional(calibration["rms_px"]),
                    f"{100.0 * calibration['fx_rel_error']:.6f}%",
                    format_optional(calibration["opencv_std_intrinsics"].get("fx")),
                    format_scientific(stability["normalized_condition_number"]),
                    corr_label,
                    format_optional(calibration["per_view_rms_max_px"]),
                    f"{coverage['yaw_span_deg']:.2f}",
                    f"{coverage['pitch_span_deg']:.2f}",
                    f"{coverage['mean_area_fraction']:.4f}",
                ]
            )
            + " |"
        )
    best = min(result["results"], key=lambda item: item["method"]["calibration"]["opencv_std_intrinsics"].get("fx", float("inf")))
    lines.extend(
        [
            "",
            "Best by fx std:",
            "",
            f"- scenario: {best['scenario']['name']}",
            f"- fx std: {best['method']['calibration']['opencv_std_intrinsics']['fx']:.6f} px",
            f"- max intrinsic corr: {best['method']['calibration']['stability']['max_intrinsic_abs_correlation']:.6f}",
        ]
    )
    lines.append("")
    lines.append(
        "Interpretation: this isolates pose coverage from image detection. It helps decide which capture poses reduce parameter variance and coupling before collecting real data."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: float | None) -> str:
    if value is None:
        return "nan"
    return f"{value:.6f}"


def format_scientific(value: float | None) -> str:
    if value is None:
        return "nan"
    return f"{value:.6e}"


if __name__ == "__main__":
    raise SystemExit(main())
