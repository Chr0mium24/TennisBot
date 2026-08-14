#!/usr/bin/env python3

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import warnings
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from stereo_eval_geometry import (
    load_calibration,
    reprojection_error,
    symmetric_epipolar_error,
    triangulate_raw,
    valid_depth,
)


@dataclass(frozen=True)
class LabelPoint:
    frame_id: int
    class_id: int
    x_norm: float
    y_norm: float
    w_norm: float
    h_norm: float
    x_px: float
    y_px: float
    w_px: float
    h_px: float
    confidence: float


FIELDNAMES = [
    "frame_id",
    "right_frame_id",
    "timestamp",
    "left_x",
    "left_y",
    "right_x",
    "right_y",
    "left_w",
    "left_h",
    "right_w",
    "right_h",
    "x3d",
    "y3d",
    "z3d",
    "vx3d",
    "vy3d",
    "vz3d",
    "speed_mps",
    "epipolar_error_px",
    "reprojection_error_px",
    "confidence",
]

FIT_FIELDNAMES = [
    "segment_id",
    "segment_label",
    "timestamp",
    "dt",
    "x_fit",
    "y_fit",
    "z_fit",
    "vx_fit",
    "vy_fit",
    "vz_fit",
    "speed_fit_mps",
]

RESIDUAL_FIELDNAMES = [
    "frame_id",
    "timestamp",
    "side",
    "x_obs",
    "y_obs",
    "z_obs",
    "x_fit",
    "y_fit",
    "z_fit",
    "error_x_m",
    "error_y_m",
    "error_z_m",
    "error_total_m",
    "error_height_m",
    "reprojection_error_px",
    "left_reprojection_error_px",
    "right_reprojection_error_px",
    "center_reprojection_error_px",
    "left_radius_obs_px",
    "right_radius_obs_px",
    "left_radius_fit_px",
    "right_radius_fit_px",
    "radius_error_px",
]


def main() -> int:
    args = parse_args()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    calib = load_calibration(Path(args.calibration))
    left_size, fps = video_size_and_fps(Path(args.left_video), args.fps)
    right_size, right_fps = video_size_and_fps(Path(args.right_video), args.fps)
    if not args.fps and right_fps > 0:
        fps = fps or right_fps
    fps = fps or 30.0

    left_prefix = args.left_prefix or Path(args.left_video).stem
    right_prefix = args.right_prefix or Path(args.right_video).stem
    left_labels = read_labels(Path(args.left_labels), left_prefix, left_size, args.class_id)
    right_labels = read_labels(Path(args.right_labels), right_prefix, right_size, args.class_id)

    common_frames = label_pair_left_frame_ids(left_labels, right_labels, args.right_frame_offset)
    rows = triangulate_label_pairs(common_frames, left_labels, right_labels, calib, fps, args.right_frame_offset)
    if not rows:
        raise RuntimeError("No valid stereo label pairs found.")

    add_velocities(rows, fps)
    all_csv = output_dir / "trajectory_yolo_labels_all.csv"
    write_trajectory_csv(all_csv, rows)

    selected_rows = select_rows(rows, args)
    selected_rows, preprocess_summary = preprocess_trajectory_rows(selected_rows, args, fps)
    selected_csv = output_dir / "trajectory_yolo_labels_main.csv"
    write_trajectory_csv(selected_csv, selected_rows)

    fit_csv = output_dir / "trajectory_yolo_labels_main_ballistic_fit.csv"
    fit_json = output_dir / "trajectory_yolo_labels_main_ballistic_fit.json"
    residual_csv = output_dir / "trajectory_yolo_labels_main_fit_residuals.csv"
    fit_rows, fit_summary, residual_rows = build_fit(selected_rows, args, calib)
    write_fit_csv(fit_csv, fit_rows)
    if residual_rows:
        write_residual_csv(residual_csv, residual_rows)
        fit_summary["residual_csv"] = str(residual_csv)
    fit_summary.update(
        {
            "source_csv": str(selected_csv),
            "all_csv": str(all_csv),
            "calibration": args.calibration,
            "left_video": args.left_video,
            "right_video": args.right_video,
            "left_labels": str(Path(args.left_labels)),
            "right_labels": str(Path(args.right_labels)),
            "right_frame_offset": args.right_frame_offset,
            "common_labeled_frames": len(common_frames),
            "valid_triangulated_frames": len(rows),
            "selected_frames": [int(row["frame_id"]) for row in selected_rows],
            "preprocess": preprocess_summary,
        }
    )
    fit_json.write_text(json.dumps(fit_summary, indent=2), encoding="utf-8")

    summary = {
        "left_video": args.left_video,
        "right_video": args.right_video,
        "calibration": args.calibration,
        "left_labels": str(Path(args.left_labels)),
        "right_labels": str(Path(args.right_labels)),
        "left_prefix": left_prefix,
        "right_prefix": right_prefix,
        "right_frame_offset": args.right_frame_offset,
        "fps": fps,
        "left_size": {"width": left_size[0], "height": left_size[1]},
        "right_size": {"width": right_size[0], "height": right_size[1]},
        "left_nonempty_labels": len(left_labels),
        "right_nonempty_labels": len(right_labels),
        "common_labeled_frames": len(common_frames),
        "valid_triangulated_frames": len(rows),
        "selected_frames": {
            "count": len(selected_rows),
            "first": int(selected_rows[0]["frame_id"]),
            "last": int(selected_rows[-1]["frame_id"]),
            "mode": args.select,
        },
        "outputs": {
            "all_csv": str(all_csv),
            "selected_csv": str(selected_csv),
            "fit_csv": str(fit_csv),
            "fit_json": str(fit_json),
            "fit_mode": args.fit_mode,
            "preprocess": preprocess_summary,
            "bounce_frame": fit_summary.get("bounce_frame"),
        },
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"common_labeled_frames={len(common_frames)} valid={len(rows)}")
    print(f"selected_frames={len(selected_rows)} range={selected_rows[0]['frame_id']}-{selected_rows[-1]['frame_id']}")
    print(f"all_csv={all_csv}")
    print(f"selected_csv={selected_csv}")
    print(f"fit_csv={fit_csv}")
    if residual_rows:
        print(f"residual_csv={residual_csv}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Triangulate a stereo tennis-ball trajectory from YOLO bbox label centers.")
    parser.add_argument("--left-video", required=True)
    parser.add_argument("--right-video", required=True)
    parser.add_argument("--calibration", required=True)
    parser.add_argument("--left-labels", default="yolo/dataset/labels/cam1")
    parser.add_argument("--right-labels", default="yolo/dataset/labels/cam2")
    parser.add_argument("--left-prefix", default="")
    parser.add_argument("--right-prefix", default="")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--class-id", type=int, default=0)
    parser.add_argument("--fps", type=float, default=0.0)
    parser.add_argument(
        "--right-frame-offset",
        type=int,
        default=0,
        help="Pair left label frame N with right label frame N+offset.",
    )
    parser.add_argument("--select", choices=["longest", "all", "range"], default="longest")
    parser.add_argument("--frame-start", type=int, default=0)
    parser.add_argument("--frame-end", type=int, default=0)
    parser.add_argument("--fit-samples", type=int, default=180)
    parser.add_argument(
        "--fit-mode",
        choices=["single", "piecewise-bounce", "fixed-gravity-bounce", "reprojection-single"],
        default="fixed-gravity-bounce",
    )
    parser.add_argument("--bounce-frame", type=int, default=0)
    parser.add_argument("--gravity-mps2", type=float, default=9.81)
    parser.add_argument("--gravity-mode", choices=["estimate-direction", "display-vertical"], default="estimate-direction")
    parser.add_argument("--gravity-direction-iterations", type=int, default=3)
    parser.add_argument("--bounce-search-steps", type=int, default=700)
    parser.add_argument("--min-bounce-side-points", type=int, default=5)
    parser.add_argument("--pixel-sigma-px", type=float, default=2.5)
    parser.add_argument("--ball-radius-mm", type=float, default=33.5)
    parser.add_argument("--radius-sigma-px", type=float, default=12.0)
    parser.add_argument("--disable-radius-constraint", action="store_true")
    parser.add_argument("--optimizer-max-nfev", type=int, default=2500)
    parser.add_argument("--preprocess-mode", choices=["raw", "outlier", "kalman"], default="kalman")
    parser.add_argument("--max-reprojection-error-px", type=float, default=20.0)
    parser.add_argument("--outlier-mad-threshold", type=float, default=4.5)
    parser.add_argument("--outlier-max-speed-mps", type=float, default=65.0)
    parser.add_argument("--kalman-position-sigma-m", type=float, default=0.04)
    parser.add_argument("--kalman-accel-sigma-mps2", type=float, default=35.0)
    return parser.parse_args()


def video_size_and_fps(video_path: Path, fps_override: float) -> tuple[tuple[int, int], float]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {video_path}")
    try:
        width = int(round(cap.get(cv2.CAP_PROP_FRAME_WIDTH)))
        height = int(round(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        fps = float(fps_override or cap.get(cv2.CAP_PROP_FPS) or 0.0)
        return (width, height), fps
    finally:
        cap.release()


def read_labels(label_dir: Path, prefix: str, image_size: tuple[int, int], class_id: int) -> dict[int, LabelPoint]:
    width, height = image_size
    pattern = re.compile(rf"^{re.escape(prefix)}_frame_(\d+)\.txt$")
    labels: dict[int, LabelPoint] = {}
    for path in sorted(label_dir.glob(f"{prefix}_frame_*.txt")):
        match = pattern.match(path.name)
        if match is None:
            continue
        frame_id = int(match.group(1))
        choices = []
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split()
            if len(parts) < 5:
                continue
            row_class = int(float(parts[0]))
            if row_class != class_id:
                continue
            x, y, w, h = (float(parts[i]) for i in range(1, 5))
            confidence = float(parts[5]) if len(parts) >= 6 else 1.0
            choices.append((confidence, w * h, row_class, x, y, w, h))
        if not choices:
            continue
        confidence, _, row_class, x, y, w, h = max(choices, key=lambda item: (item[0], item[1]))
        labels[frame_id] = LabelPoint(
            frame_id=frame_id,
            class_id=row_class,
            x_norm=x,
            y_norm=y,
            w_norm=w,
            h_norm=h,
            x_px=x * width,
            y_px=y * height,
            w_px=w * width,
            h_px=h * height,
            confidence=confidence,
        )
    return labels


def label_pair_left_frame_ids(
    left_labels: dict[int, LabelPoint],
    right_labels: dict[int, LabelPoint],
    right_frame_offset: int,
) -> list[int]:
    return sorted(frame_id for frame_id in left_labels if frame_id + right_frame_offset in right_labels)


def triangulate_label_pairs(
    frame_ids: list[int],
    left_labels: dict[int, LabelPoint],
    right_labels: dict[int, LabelPoint],
    calib: dict[str, np.ndarray],
    fps: float,
    right_frame_offset: int = 0,
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for frame_id in frame_ids:
        left = left_labels[frame_id]
        right = right_labels[frame_id + right_frame_offset]
        left_xy = (left.x_px, left.y_px)
        right_xy = (right.x_px, right.y_px)
        point = triangulate_raw(calib, left_xy, right_xy)
        if point is None or not valid_depth(calib, point):
            continue
        epi = symmetric_epipolar_error(calib["F"], left_xy, right_xy)
        reproj = reprojection_error(calib, point, left_xy, right_xy)
        confidence = min(left.confidence, right.confidence)
        rows.append(
            {
                "frame_id": int(frame_id),
                "right_frame_id": int(right.frame_id),
                "timestamp": round(frame_id / fps, 6),
                "left_x": round(left.x_px, 3),
                "left_y": round(left.y_px, 3),
                "right_x": round(right.x_px, 3),
                "right_y": round(right.y_px, 3),
                "left_w": round(left.w_px, 3),
                "left_h": round(left.h_px, 3),
                "right_w": round(right.w_px, 3),
                "right_h": round(right.h_px, 3),
                "x3d": round(float(point[0]), 6),
                "y3d": round(float(point[1]), 6),
                "z3d": round(float(point[2]), 6),
                "vx3d": "",
                "vy3d": "",
                "vz3d": "",
                "speed_mps": "",
                "epipolar_error_px": round(epi, 6),
                "reprojection_error_px": round(reproj, 6),
                "confidence": round(confidence, 6),
            }
        )
    return rows


def add_velocities(rows: list[dict[str, object]], fps: float) -> None:
    for run in consecutive_runs(rows):
        if len(run) < 2:
            continue
        points = np.array([[float(row["x3d"]), float(row["y3d"]), float(row["z3d"])] for row in run], dtype=np.float64)
        times = np.array([float(row["timestamp"]) for row in run], dtype=np.float64)
        velocities = np.zeros_like(points)
        for i in range(len(run)):
            if i == 0:
                dt = max(times[1] - times[0], 1.0 / fps)
                velocities[i] = (points[1] - points[0]) / dt
            elif i == len(run) - 1:
                dt = max(times[-1] - times[-2], 1.0 / fps)
                velocities[i] = (points[-1] - points[-2]) / dt
            else:
                dt = max(times[i + 1] - times[i - 1], 1.0 / fps)
                velocities[i] = (points[i + 1] - points[i - 1]) / dt
        for row, velocity in zip(run, velocities, strict=True):
            row["vx3d"] = round(float(velocity[0]), 6)
            row["vy3d"] = round(float(velocity[1]), 6)
            row["vz3d"] = round(float(velocity[2]), 6)
            row["speed_mps"] = round(float(np.linalg.norm(velocity)), 6)


def preprocess_trajectory_rows(
    rows: list[dict[str, object]],
    args: argparse.Namespace,
    fps: float,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    mode = getattr(args, "preprocess_mode", "kalman")
    copied = [dict(row) for row in rows]
    summary: dict[str, object] = {
        "mode": mode,
        "input_points": len(rows),
        "output_points": len(copied),
        "removed_points": 0,
        "removed_frames": [],
        "kalman_applied": False,
    }
    if mode == "raw" or len(copied) < 3:
        add_velocities(copied, fps)
        return copied, summary

    filtered, reprojection_summary = filter_reprojection_error_points(
        copied,
        max_reprojection_error_px=float(getattr(args, "max_reprojection_error_px", 20.0)),
    )
    summary.update(reprojection_summary)
    reprojection_filtered = filtered

    filtered, outlier_summary = remove_extreme_trajectory_points(
        filtered,
        mad_threshold=float(getattr(args, "outlier_mad_threshold", 4.5)),
        max_speed_mps=float(getattr(args, "outlier_max_speed_mps", 65.0)),
    )
    summary.update(outlier_summary)
    removed_frames = sorted({int(row["frame_id"]) for row in copied} - {int(row["frame_id"]) for row in filtered})
    summary["removed_points"] = len(removed_frames)
    summary["removed_frames"] = removed_frames
    summary["output_points"] = len(filtered)

    required_points = required_preprocess_points(args)
    if len(filtered) < required_points:
        summary["outlier_filter_fallback"] = (
            f"kept reprojection-filtered selection because outlier filtering left {len(filtered)} points; "
            f"{required_points} are required for the selected fit"
        )
        filtered = reprojection_filtered
        removed_frames = sorted({int(row["frame_id"]) for row in copied} - {int(row["frame_id"]) for row in filtered})
        summary["output_points"] = len(filtered)
        summary["removed_points"] = len(removed_frames)
        summary["removed_frames"] = removed_frames

    if mode == "kalman" and len(filtered) >= 3:
        filtered, kalman_summary = smooth_rows_with_kalman(
            filtered,
            gravity_mps2=float(getattr(args, "gravity_mps2", 9.81)),
            position_sigma_m=float(getattr(args, "kalman_position_sigma_m", 0.04)),
            accel_sigma_mps2=float(getattr(args, "kalman_accel_sigma_mps2", 35.0)),
        )
        summary.update(kalman_summary)

    add_velocities(filtered, fps)
    summary["output_points"] = len(filtered)
    return filtered, summary


def filter_reprojection_error_points(
    rows: list[dict[str, object]],
    *,
    max_reprojection_error_px: float,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    if max_reprojection_error_px <= 0.0:
        return rows, {
            "reprojection_filter": {
                "enabled": False,
                "max_reprojection_error_px": float(max_reprojection_error_px),
            },
        }
    filtered = [row for row in rows if float(row.get("reprojection_error_px") or 0.0) <= max_reprojection_error_px]
    kept_frames = {int(row["frame_id"]) for row in filtered}
    removed_frames = [int(row["frame_id"]) for row in rows if int(row["frame_id"]) not in kept_frames]
    return filtered, {
        "reprojection_filter": {
            "enabled": True,
            "max_reprojection_error_px": float(max_reprojection_error_px),
            "removed_points": len(removed_frames),
            "removed_frames": removed_frames,
        },
        "removed_points": len(removed_frames),
        "removed_frames": removed_frames,
        "output_points": len(filtered),
    }


def required_preprocess_points(args: argparse.Namespace) -> int:
    fit_mode = getattr(args, "fit_mode", "fixed-gravity-bounce")
    if fit_mode in {"piecewise-bounce", "fixed-gravity-bounce"}:
        return max(6, int(getattr(args, "min_bounce_side_points", 5)) * 2)
    if fit_mode == "reprojection-single":
        return 4
    return 3


def remove_extreme_trajectory_points(
    rows: list[dict[str, object]],
    *,
    mad_threshold: float,
    max_speed_mps: float,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    keep_frames = {int(row["frame_id"]) for row in rows}
    local_scores = local_prediction_scores(rows)

    finite_scores = np.array([score for score in local_scores.values() if math.isfinite(score)], dtype=np.float64)
    if finite_scores.size:
        median = float(np.median(finite_scores))
        mad = float(np.median(np.abs(finite_scores - median)))
        robust_sigma = 1.4826 * mad
        local_threshold = max(0.18, median + max(0.0, mad_threshold) * max(robust_sigma, 1e-9))
    else:
        median = 0.0
        robust_sigma = 0.0
        local_threshold = 0.18

    for run in consecutive_runs(rows):
        for index, row in enumerate(run):
            frame_id = int(row["frame_id"])
            score = local_scores.get(frame_id, 0.0)
            previous_score = local_scores.get(int(run[index - 1]["frame_id"]), 0.0) if index > 0 else 0.0
            next_score = local_scores.get(int(run[index + 1]["frame_id"]), 0.0) if index + 1 < len(run) else 0.0
            if (
                math.isfinite(score)
                and score > local_threshold
                and score >= previous_score
                and score >= next_score
            ):
                keep_frames.discard(frame_id)

    for run in consecutive_runs(rows):
        for left, right in zip(run, run[1:], strict=False):
            dt = float(right["timestamp"]) - float(left["timestamp"])
            if dt <= 1e-9:
                continue
            speed = float(np.linalg.norm(row_point(right) - row_point(left)) / dt)
            if speed <= max_speed_mps:
                continue
            remove = worse_measurement_row(left, right, local_scores)
            keep_frames.discard(int(remove["frame_id"]))

    filtered = [row for row in rows if int(row["frame_id"]) in keep_frames]
    removed_frames = [int(row["frame_id"]) for row in rows if int(row["frame_id"]) not in keep_frames]
    return filtered, {
        "outlier_filter": {
            "method": "local linear residual MAD plus maximum inter-frame speed",
            "mad_threshold": float(mad_threshold),
            "max_speed_mps": float(max_speed_mps),
            "local_residual_median_m": round(median, 6),
            "local_residual_sigma_m": round(robust_sigma, 6),
            "local_residual_threshold_m": round(local_threshold, 6),
            "removed_points": len(removed_frames),
            "removed_frames": removed_frames,
        },
        "output_points": len(filtered),
    }


def local_prediction_scores(rows: list[dict[str, object]]) -> dict[int, float]:
    scores = {int(row["frame_id"]): 0.0 for row in rows}
    for run in consecutive_runs(rows):
        if len(run) < 3:
            continue
        for index in range(1, len(run) - 1):
            prev_row = run[index - 1]
            row = run[index]
            next_row = run[index + 1]
            t0 = float(prev_row["timestamp"])
            t1 = float(row["timestamp"])
            t2 = float(next_row["timestamp"])
            span = t2 - t0
            if span <= 1e-9:
                continue
            alpha = (t1 - t0) / span
            predicted = row_point(prev_row) * (1.0 - alpha) + row_point(next_row) * alpha
            scores[int(row["frame_id"])] = float(np.linalg.norm(row_point(row) - predicted))
    return scores


def worse_measurement_row(
    left: dict[str, object],
    right: dict[str, object],
    local_scores: dict[int, float],
) -> dict[str, object]:
    left_key = int(left["frame_id"])
    right_key = int(right["frame_id"])
    left_score = (
        local_scores.get(left_key, 0.0),
        float(left.get("reprojection_error_px") or 0.0),
        -float(left.get("confidence") or 0.0),
    )
    right_score = (
        local_scores.get(right_key, 0.0),
        float(right.get("reprojection_error_px") or 0.0),
        -float(right.get("confidence") or 0.0),
    )
    return left if left_score >= right_score else right


def smooth_rows_with_kalman(
    rows: list[dict[str, object]],
    *,
    gravity_mps2: float,
    position_sigma_m: float,
    accel_sigma_mps2: float,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    times = np.array([float(row["timestamp"]) for row in rows], dtype=np.float64)
    measurements = np.array([row_point(row) for row in rows], dtype=np.float64)
    smoothed = rts_smooth_positions(
        times,
        measurements,
        gravity_camera=np.array([0.0, float(gravity_mps2), 0.0], dtype=np.float64),
        position_sigma_m=max(1e-4, position_sigma_m),
        accel_sigma_mps2=max(1e-4, accel_sigma_mps2),
    )
    output = [dict(row) for row in rows]
    deltas = np.linalg.norm(smoothed - measurements, axis=1)
    for row, point in zip(output, smoothed, strict=True):
        row["x3d"] = round(float(point[0]), 6)
        row["y3d"] = round(float(point[1]), 6)
        row["z3d"] = round(float(point[2]), 6)
    return output, {
        "kalman_applied": True,
        "kalman": {
            "model": "constant-velocity state with gravity control and RTS smoothing",
            "position_sigma_m": float(position_sigma_m),
            "accel_sigma_mps2": float(accel_sigma_mps2),
            "gravity_camera_mps2": [0.0, float(gravity_mps2), 0.0],
            "mean_position_adjustment_m": round(float(np.mean(deltas)), 6),
            "max_position_adjustment_m": round(float(np.max(deltas)), 6),
        },
    }


def rts_smooth_positions(
    times: np.ndarray,
    measurements: np.ndarray,
    *,
    gravity_camera: np.ndarray,
    position_sigma_m: float,
    accel_sigma_mps2: float,
) -> np.ndarray:
    n = len(measurements)
    state = np.zeros(6, dtype=np.float64)
    state[:3] = measurements[0]
    if n > 1:
        dt0 = max(float(times[1] - times[0]), 1e-3)
        state[3:] = (measurements[1] - measurements[0]) / dt0 - 0.5 * gravity_camera * dt0
    covariance = np.diag([position_sigma_m**2] * 3 + [25.0] * 3).astype(np.float64)
    measurement_model = np.zeros((3, 6), dtype=np.float64)
    measurement_model[:, :3] = np.eye(3)
    measurement_cov = np.eye(3, dtype=np.float64) * position_sigma_m**2

    filtered_states: list[np.ndarray] = []
    filtered_covariances: list[np.ndarray] = []
    predicted_states: list[np.ndarray] = []
    predicted_covariances: list[np.ndarray] = []
    transitions: list[np.ndarray] = []

    for index, measurement in enumerate(measurements):
        if index == 0:
            predicted_state = state.copy()
            predicted_cov = covariance.copy()
            transition = np.eye(6, dtype=np.float64)
        else:
            dt = max(float(times[index] - times[index - 1]), 1e-3)
            transition, control, process_cov = kalman_motion_matrices(dt, gravity_camera, accel_sigma_mps2)
            predicted_state = transition @ state + control
            predicted_cov = transition @ covariance @ transition.T + process_cov

        innovation = measurement - measurement_model @ predicted_state
        innovation_cov = measurement_model @ predicted_cov @ measurement_model.T + measurement_cov
        gain = predicted_cov @ measurement_model.T @ np.linalg.inv(innovation_cov)
        state = predicted_state + gain @ innovation
        covariance = (np.eye(6, dtype=np.float64) - gain @ measurement_model) @ predicted_cov

        predicted_states.append(predicted_state)
        predicted_covariances.append(predicted_cov)
        filtered_states.append(state.copy())
        filtered_covariances.append(covariance.copy())
        transitions.append(transition)

    smoothed_states = [state.copy() for state in filtered_states]
    smoothed_covariances = [cov.copy() for cov in filtered_covariances]
    for index in range(n - 2, -1, -1):
        transition = transitions[index + 1]
        gain = filtered_covariances[index] @ transition.T @ np.linalg.inv(predicted_covariances[index + 1])
        smoothed_states[index] = filtered_states[index] + gain @ (smoothed_states[index + 1] - predicted_states[index + 1])
        smoothed_covariances[index] = (
            filtered_covariances[index]
            + gain @ (smoothed_covariances[index + 1] - predicted_covariances[index + 1]) @ gain.T
        )
    return np.array([state[:3] for state in smoothed_states], dtype=np.float64)


def kalman_motion_matrices(
    dt: float,
    gravity_camera: np.ndarray,
    accel_sigma_mps2: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    transition = np.eye(6, dtype=np.float64)
    transition[:3, 3:] = np.eye(3) * dt
    control = np.zeros(6, dtype=np.float64)
    control[:3] = 0.5 * gravity_camera * dt * dt
    control[3:] = gravity_camera * dt
    q = accel_sigma_mps2**2
    block = np.array(
        [
            [0.25 * dt**4, 0.5 * dt**3],
            [0.5 * dt**3, dt**2],
        ],
        dtype=np.float64,
    ) * q
    process_cov = np.zeros((6, 6), dtype=np.float64)
    for axis in range(3):
        process_cov[axis, axis] = block[0, 0]
        process_cov[axis, axis + 3] = block[0, 1]
        process_cov[axis + 3, axis] = block[1, 0]
        process_cov[axis + 3, axis + 3] = block[1, 1]
    return transition, control, process_cov


def row_point(row: dict[str, object]) -> np.ndarray:
    return np.array([float(row["x3d"]), float(row["y3d"]), float(row["z3d"])], dtype=np.float64)


def select_rows(rows: list[dict[str, object]], args: argparse.Namespace) -> list[dict[str, object]]:
    if args.select == "all":
        return rows
    if args.select == "range":
        if args.frame_end < args.frame_start:
            raise ValueError("--frame-end must be >= --frame-start")
        selected = [row for row in rows if args.frame_start <= int(row["frame_id"]) <= args.frame_end]
        if not selected:
            raise ValueError("No valid rows in requested frame range.")
        return selected
    return longest_consecutive_run(rows)


def longest_consecutive_run(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    return max(consecutive_runs(rows), key=len)


def consecutive_runs(rows: list[dict[str, object]]) -> list[list[dict[str, object]]]:
    runs: list[list[dict[str, object]]] = []
    current: list[dict[str, object]] = []
    previous_frame: int | None = None
    for row in rows:
        frame_id = int(row["frame_id"])
        if previous_frame is None or frame_id == previous_frame + 1:
            current.append(row)
        else:
            runs.append(current)
            current = [row]
        previous_frame = frame_id
    if current:
        runs.append(current)
    return runs


def build_fit(
    rows: list[dict[str, object]], args: argparse.Namespace, calib: dict[str, np.ndarray]
) -> tuple[list[dict[str, object]], dict[str, object], list[dict[str, object]]]:
    if args.fit_mode == "single":
        fit_rows, summary = fit_constant_acceleration(rows, args.fit_samples, "single", "single fit")
        summary["fit_mode"] = "single"
        return fit_rows, summary, []
    if args.fit_mode == "reprojection-single":
        return fit_reprojection_single(rows, args, calib)

    return fit_fixed_gravity_bounce(
        rows=rows,
        samples=args.fit_samples,
        gravity_mps2=args.gravity_mps2,
        gravity_mode=args.gravity_mode,
        gravity_direction_iterations=args.gravity_direction_iterations,
        search_steps=args.bounce_search_steps,
        min_side_points=args.min_bounce_side_points,
        bounce_frame=args.bounce_frame,
        requested_mode=args.fit_mode,
    )


def fit_reprojection_single(
    rows: list[dict[str, object]],
    args: argparse.Namespace,
    calib: dict[str, np.ndarray],
) -> tuple[list[dict[str, object]], dict[str, object], list[dict[str, object]]]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        from scipy.optimize import least_squares

    if len(rows) < 4:
        raise ValueError("Need at least 4 points for a reprojection trajectory fit.")

    times = np.array([float(row["timestamp"]) for row in rows], dtype=np.float64)
    t0 = float(times[0])
    dt = times - t0
    obs_left = np.array([[float(row["left_x"]), float(row["left_y"])] for row in rows], dtype=np.float64)
    obs_right = np.array([[float(row["right_x"]), float(row["right_y"])] for row in rows], dtype=np.float64)
    obs_left_radius = np.array(
        [0.25 * (float(row["left_w"]) + float(row["left_h"])) for row in rows],
        dtype=np.float64,
    )
    obs_right_radius = np.array(
        [0.25 * (float(row["right_w"]) + float(row["right_h"])) for row in rows],
        dtype=np.float64,
    )

    gravity_camera, gravity_summary = single_fit_gravity_camera(rows, args.gravity_mps2, args.gravity_mode)
    initial_state = initial_fixed_gravity_state(rows, gravity_camera)
    pixel_sigma = max(float(args.pixel_sigma_px), 1e-6)
    radius_sigma = max(float(args.radius_sigma_px), 1e-6)
    ball_radius_m = float(args.ball_radius_mm) / 1000.0
    use_radius = not args.disable_radius_constraint and ball_radius_m > 0.0

    def objective(params: np.ndarray) -> np.ndarray:
        points = trajectory_points_camera(params[:3], params[3:], gravity_camera, dt)
        left_fit, right_fit, right_camera = project_stereo_points(calib, points)
        if not np.all(np.isfinite(left_fit)) or not np.all(np.isfinite(right_fit)):
            return np.full(reprojection_residual_length(len(rows), use_radius), 1e6, dtype=np.float64)

        residuals = [
            ((left_fit - obs_left) / pixel_sigma).ravel(),
            ((right_fit - obs_right) / pixel_sigma).ravel(),
        ]
        depth_penalty = np.concatenate(
            [
                np.maximum(0.0, 0.05 - points[:, 2]) / 0.01,
                np.maximum(0.0, 0.05 - right_camera[:, 2]) / 0.01,
            ]
        )
        residuals.append(depth_penalty)
        if use_radius:
            left_radius_fit, right_radius_fit = projected_ball_radii_px(calib, points, right_camera, ball_radius_m)
            residuals.extend(
                [
                    (left_radius_fit - obs_left_radius) / radius_sigma,
                    (right_radius_fit - obs_right_radius) / radius_sigma,
                ]
            )
        return np.concatenate(residuals)

    lower = np.array([-50.0, -50.0, 0.05, -120.0, -120.0, -120.0], dtype=np.float64)
    upper = np.array([50.0, 50.0, 200.0, 120.0, 120.0, 120.0], dtype=np.float64)
    initial_state = np.clip(initial_state, lower + 1e-6, upper - 1e-6)
    result = least_squares(
        objective,
        initial_state,
        bounds=(lower, upper),
        loss="soft_l1",
        f_scale=1.0,
        x_scale=np.array([1.0, 1.0, 8.0, 8.0, 8.0, 8.0], dtype=np.float64),
        max_nfev=int(args.optimizer_max_nfev),
    )

    params = result.x
    fit_rows = sample_reprojection_single_fit(
        start_time=float(times[0]),
        end_time=float(times[-1]),
        t0=t0,
        p0=params[:3],
        v0=params[3:],
        gravity_camera=gravity_camera,
        samples=args.fit_samples,
    )
    residual_rows, metrics = residual_rows_reprojection_single(
        rows=rows,
        calib=calib,
        t0=t0,
        p0=params[:3],
        v0=params[3:],
        gravity_camera=gravity_camera,
        ball_radius_m=ball_radius_m,
        use_radius=use_radius,
    )
    initial_residual_rows, initial_metrics = residual_rows_reprojection_single(
        rows=rows,
        calib=calib,
        t0=t0,
        p0=initial_state[:3],
        v0=initial_state[3:],
        gravity_camera=gravity_camera,
        ball_radius_m=ball_radius_m,
        use_radius=use_radius,
    )
    del initial_residual_rows

    summary = {
        "model": (
            "single-segment fixed-gravity trajectory optimized directly against left/right image "
            "center reprojection error; optional weak projected ball-radius constraint"
        ),
        "fit_mode": "reprojection-single",
        "frame_start": int(rows[0]["frame_id"]),
        "frame_end": int(rows[-1]["frame_id"]),
        "points": len(rows),
        "t0": t0,
        "gravity_mps2": float(args.gravity_mps2),
        "gravity_mode": args.gravity_mode,
        "gravity_camera_mps2": round_list(gravity_camera, 6),
        "gravity_display_mps2": round_list(camera_vector_to_display(gravity_camera), 6),
        "gravity_estimate": gravity_summary,
        "p0_m": round_list(params[:3], 6),
        "v0_mps": round_list(params[3:], 6),
        "initial_p0_m": round_list(initial_state[:3], 6),
        "initial_v0_mps": round_list(initial_state[3:], 6),
        "pixel_sigma_px": float(pixel_sigma),
        "ball_radius_mm": float(args.ball_radius_mm),
        "radius_constraint_enabled": bool(use_radius),
        "radius_sigma_px": float(radius_sigma),
        "optimizer": {
            "success": bool(result.success),
            "status": int(result.status),
            "message": str(result.message),
            "nfev": int(result.nfev),
            "cost": float(result.cost),
            "optimality": float(result.optimality),
        },
        "metrics": metrics,
        "initial_metrics": initial_metrics,
    }
    return fit_rows, summary, residual_rows


def reprojection_residual_length(point_count: int, use_radius: bool) -> int:
    length = point_count * 4 + point_count * 2
    if use_radius:
        length += point_count * 2
    return length


def single_fit_gravity_camera(
    rows: list[dict[str, object]],
    gravity_mps2: float,
    gravity_mode: str,
) -> tuple[np.ndarray, dict[str, object]]:
    if gravity_mode == "display-vertical":
        gravity_display = gravity_vector_display(gravity_mps2)
        return display_velocity_to_camera(gravity_display), {
            "method": "forced display vertical for single reprojection fit",
        }

    times = np.array([float(row["timestamp"]) for row in rows], dtype=np.float64)
    dt = times - float(times[0])
    display_points = rows_to_display_points(rows)
    design = np.column_stack([np.ones_like(dt), dt, 0.5 * dt * dt])
    coeffs, _, _, _ = np.linalg.lstsq(design, display_points, rcond=None)
    gravity_display = normalize_gravity_display_vector(coeffs[2], gravity_mps2)
    return display_velocity_to_camera(gravity_display), {
        "method": "single-segment free-acceleration direction normalized to fixed gravity magnitude",
        "free_acceleration_display_mps2": round_list(coeffs[2], 6),
        "normalized_gravity_display_mps2": round_list(gravity_display, 6),
    }


def initial_fixed_gravity_state(rows: list[dict[str, object]], gravity_camera: np.ndarray) -> np.ndarray:
    times = np.array([float(row["timestamp"]) for row in rows], dtype=np.float64)
    dt = times - float(times[0])
    points = np.array([[float(row["x3d"]), float(row["y3d"]), float(row["z3d"])] for row in rows], dtype=np.float64)
    target = points - 0.5 * dt[:, None] * dt[:, None] * gravity_camera[None, :]
    design = np.column_stack([np.ones_like(dt), dt])
    coeffs, _, _, _ = np.linalg.lstsq(design, target, rcond=None)
    return np.concatenate([coeffs[0], coeffs[1]])


def trajectory_points_camera(
    p0: np.ndarray,
    v0: np.ndarray,
    gravity_camera: np.ndarray,
    dt: np.ndarray,
) -> np.ndarray:
    return p0[None, :] + dt[:, None] * v0[None, :] + 0.5 * dt[:, None] * dt[:, None] * gravity_camera[None, :]


def project_stereo_points(
    calib: dict[str, np.ndarray],
    points_camera: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    points = np.asarray(points_camera, dtype=np.float64).reshape(-1, 1, 3)
    zero = np.zeros((3, 1), dtype=np.float64)
    left, _ = cv2.projectPoints(points, zero, zero, calib["K1"], calib["d1"])
    rvec, _ = cv2.Rodrigues(calib["R"])
    right, _ = cv2.projectPoints(points, rvec, calib["t"], calib["K2"], calib["d2"])
    right_camera = (calib["R"] @ points_camera.T + calib["t"]).T
    return left.reshape(-1, 2), right.reshape(-1, 2), right_camera


def projected_ball_radii_px(
    calib: dict[str, np.ndarray],
    points_camera: np.ndarray,
    right_camera: np.ndarray,
    ball_radius_m: float,
) -> tuple[np.ndarray, np.ndarray]:
    f_left = math.sqrt(float(calib["K1"][0, 0]) * float(calib["K1"][1, 1]))
    f_right = math.sqrt(float(calib["K2"][0, 0]) * float(calib["K2"][1, 1]))
    left_depth = np.maximum(points_camera[:, 2], 1e-6)
    right_depth = np.maximum(right_camera[:, 2], 1e-6)
    return f_left * ball_radius_m / left_depth, f_right * ball_radius_m / right_depth


def sample_reprojection_single_fit(
    *,
    start_time: float,
    end_time: float,
    t0: float,
    p0: np.ndarray,
    v0: np.ndarray,
    gravity_camera: np.ndarray,
    samples: int,
) -> list[dict[str, object]]:
    sample_count = max(samples, 2)
    times = np.linspace(start_time, end_time, sample_count)
    dt = times - t0
    points = trajectory_points_camera(p0, v0, gravity_camera, dt)
    velocities = v0[None, :] + dt[:, None] * gravity_camera[None, :]
    fit_rows: list[dict[str, object]] = []
    for timestamp, rel_dt, point, velocity in zip(times, dt, points, velocities, strict=True):
        fit_rows.append(
            {
                "segment_id": "reprojection_single",
                "segment_label": "single image reprojection fit",
                "timestamp": round(float(timestamp), 6),
                "dt": round(float(rel_dt), 6),
                "x_fit": round(float(point[0]), 6),
                "y_fit": round(float(point[1]), 6),
                "z_fit": round(float(point[2]), 6),
                "vx_fit": round(float(velocity[0]), 6),
                "vy_fit": round(float(velocity[1]), 6),
                "vz_fit": round(float(velocity[2]), 6),
                "speed_fit_mps": round(float(np.linalg.norm(velocity)), 6),
            }
        )
    return fit_rows


def residual_rows_reprojection_single(
    *,
    rows: list[dict[str, object]],
    calib: dict[str, np.ndarray],
    t0: float,
    p0: np.ndarray,
    v0: np.ndarray,
    gravity_camera: np.ndarray,
    ball_radius_m: float,
    use_radius: bool,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    times = np.array([float(row["timestamp"]) for row in rows], dtype=np.float64)
    dt = times - t0
    points = trajectory_points_camera(p0, v0, gravity_camera, dt)
    velocities = v0[None, :] + dt[:, None] * gravity_camera[None, :]
    del velocities
    left_fit, right_fit, right_camera = project_stereo_points(calib, points)
    left_obs = np.array([[float(row["left_x"]), float(row["left_y"])] for row in rows], dtype=np.float64)
    right_obs = np.array([[float(row["right_x"]), float(row["right_y"])] for row in rows], dtype=np.float64)
    left_error = np.linalg.norm(left_fit - left_obs, axis=1)
    right_error = np.linalg.norm(right_fit - right_obs, axis=1)
    center_error = np.sqrt(0.5 * (left_error * left_error + right_error * right_error))

    if use_radius:
        left_radius_fit, right_radius_fit = projected_ball_radii_px(calib, points, right_camera, ball_radius_m)
    else:
        left_radius_fit = np.full(len(rows), np.nan)
        right_radius_fit = np.full(len(rows), np.nan)
    left_radius_obs = np.array([0.25 * (float(row["left_w"]) + float(row["left_h"])) for row in rows], dtype=np.float64)
    right_radius_obs = np.array([0.25 * (float(row["right_w"]) + float(row["right_h"])) for row in rows], dtype=np.float64)
    if use_radius:
        radius_error = np.sqrt(
            0.5
            * (
                (left_radius_fit - left_radius_obs) * (left_radius_fit - left_radius_obs)
                + (right_radius_fit - right_radius_obs) * (right_radius_fit - right_radius_obs)
            )
        )
    else:
        radius_error = np.full(len(rows), np.nan)

    obs_camera = np.array([[float(row["x3d"]), float(row["y3d"]), float(row["z3d"])] for row in rows], dtype=np.float64)
    residual_camera = obs_camera - points
    residual_display = camera_residuals_to_display(residual_camera)
    output_rows: list[dict[str, object]] = []
    for i, row in enumerate(rows):
        radius_error_value = "" if not use_radius else round(float(radius_error[i]), 6)
        output_rows.append(
            {
                "frame_id": int(row["frame_id"]),
                "timestamp": round(float(row["timestamp"]), 6),
                "side": "single",
                "x_obs": round(float(row["x3d"]), 6),
                "y_obs": round(float(row["y3d"]), 6),
                "z_obs": round(float(row["z3d"]), 6),
                "x_fit": round(float(points[i, 0]), 6),
                "y_fit": round(float(points[i, 1]), 6),
                "z_fit": round(float(points[i, 2]), 6),
                "error_x_m": round(float(residual_camera[i, 0]), 6),
                "error_y_m": round(float(residual_camera[i, 1]), 6),
                "error_z_m": round(float(residual_camera[i, 2]), 6),
                "error_total_m": round(float(np.linalg.norm(residual_camera[i])), 6),
                "error_height_m": round(float(residual_display[i, 2]), 6),
                "reprojection_error_px": round(float(center_error[i]), 6),
                "left_reprojection_error_px": round(float(left_error[i]), 6),
                "right_reprojection_error_px": round(float(right_error[i]), 6),
                "center_reprojection_error_px": round(float(center_error[i]), 6),
                "left_radius_obs_px": round(float(left_radius_obs[i]), 6),
                "right_radius_obs_px": round(float(right_radius_obs[i]), 6),
                "left_radius_fit_px": "" if not use_radius else round(float(left_radius_fit[i]), 6),
                "right_radius_fit_px": "" if not use_radius else round(float(right_radius_fit[i]), 6),
                "radius_error_px": radius_error_value,
            }
        )

    metrics = {
        "left_center_rms_px": rms(left_error),
        "right_center_rms_px": rms(right_error),
        "stereo_center_rms_px": rms(center_error),
        "left_center_median_px": float(np.median(left_error)),
        "right_center_median_px": float(np.median(right_error)),
        "stereo_center_median_px": float(np.median(center_error)),
        "center_max_px": float(np.max(center_error)),
        "triangulated_3d_rms_difference_m": residual_rms_total(residual_camera),
        "triangulated_3d_max_difference_m": float(np.max(np.linalg.norm(residual_camera, axis=1))),
    }
    if use_radius:
        metrics.update(
            {
                "radius_rms_px": rms(radius_error),
                "radius_median_px": float(np.median(radius_error)),
                "radius_max_px": float(np.max(radius_error)),
            }
        )
    return output_rows, metrics


def camera_vector_to_display(vector_camera: np.ndarray) -> np.ndarray:
    return np.array([vector_camera[0], vector_camera[2], -vector_camera[1]], dtype=np.float64)


def camera_residuals_to_display(residuals_camera: np.ndarray) -> np.ndarray:
    return np.column_stack([residuals_camera[:, 0], residuals_camera[:, 2], -residuals_camera[:, 1]])


def rms(values: np.ndarray) -> float:
    if values.size == 0:
        return 0.0
    return float(math.sqrt(np.mean(values * values)))


def fit_fixed_gravity_bounce(
    *,
    rows: list[dict[str, object]],
    samples: int,
    gravity_mps2: float,
    gravity_mode: str,
    gravity_direction_iterations: int,
    search_steps: int,
    min_side_points: int,
    bounce_frame: int,
    requested_mode: str,
) -> tuple[list[dict[str, object]], dict[str, object], list[dict[str, object]]]:
    min_side_points = max(3, min_side_points)
    if len(rows) < min_side_points * 2:
        raise ValueError(f"Need at least {min_side_points * 2} points for an automatic bounce fit.")

    frames = np.array([int(row["frame_id"]) for row in rows], dtype=np.float64)
    times = np.array([float(row["timestamp"]) for row in rows], dtype=np.float64)
    display_points = rows_to_display_points(rows)
    gravity_display_mps2, gravity_estimate = choose_gravity_display_vector(
        times=times,
        frames=frames,
        display_points=display_points,
        gravity_mps2=gravity_mps2,
        gravity_mode=gravity_mode,
        search_steps=search_steps,
        min_side_points=min_side_points,
        iterations=gravity_direction_iterations,
    )

    if bounce_frame:
        matches = [float(row["timestamp"]) for row in rows if int(row["frame_id"]) == bounce_frame]
        if not matches:
            raise ValueError(f"--bounce-frame {bounce_frame} is not present in selected trajectory rows.")
        solved = solve_piecewise_fixed_gravity(
            times, display_points, matches[0], gravity_display_mps2, min_side_points
        )
        if solved is None:
            raise ValueError(f"Not enough points around --bounce-frame {bounce_frame}.")
        top_candidates: list[dict[str, object]] = []
        search_info = {"method": "manual frame override", "requested_bounce_frame": int(bounce_frame)}
    else:
        solved, top_candidates, search_info = estimate_bounce_by_fixed_gravity(
            times=times,
            frames=frames,
            display_points=display_points,
            gravity_display_mps2=gravity_display_mps2,
            search_steps=search_steps,
            min_side_points=min_side_points,
        )

    tb = float(solved["timestamp"])
    coeffs = solved["coeffs"]
    predicted_display = solved["predicted_display"]
    residuals_display = display_points - predicted_display
    residuals_camera = display_residuals_to_camera(residuals_display)
    frame_float = float(np.interp(tb, times, frames))
    min_height_index = int(np.argmin(display_points[:, 2]))
    pre_mask = times <= tb
    post_mask = times >= tb

    fit_rows = sample_fixed_gravity_bounce(
        start_time=float(times[0]),
        end_time=float(times[-1]),
        bounce_time=tb,
        coeffs=coeffs,
        gravity_display_mps2=gravity_display_mps2,
        samples=samples,
    )
    residual_rows = residual_rows_fixed_gravity_bounce(rows, tb, coeffs, gravity_display_mps2)

    pre_velocity_display = coeffs[1]
    post_velocity_display = coeffs[2]
    bounce_position_display = coeffs[0]
    summary = {
        "model": (
            "piecewise fixed-gravity ballistic fit with continuous bounce position and "
            "independent pre/post-bounce velocities; display height is -camera_y"
        ),
        "fit_mode": "fixed-gravity-bounce",
        "requested_fit_mode": requested_mode,
        "gravity_mps2": float(gravity_mps2),
        "gravity_mode": gravity_mode,
        "gravity_display_mps2": round_list(gravity_display_mps2, 6),
        "gravity_camera_mps2": round_list(display_velocity_to_camera(gravity_display_mps2), 6),
        "gravity_estimate": gravity_estimate,
        "bounce_frame": int(round(frame_float)),
        "bounce_frame_float": frame_float,
        "bounce_timestamp": tb,
        "bounce_position_camera_m": round_list(display_point_to_camera(bounce_position_display), 6),
        "bounce_position_display_m": round_list(bounce_position_display, 6),
        "pre_bounce_velocity_camera_mps": round_list(display_velocity_to_camera(pre_velocity_display), 6),
        "post_bounce_velocity_camera_mps": round_list(display_velocity_to_camera(post_velocity_display), 6),
        "pre_bounce_velocity_display_mps": round_list(pre_velocity_display, 6),
        "post_bounce_velocity_display_mps": round_list(post_velocity_display, 6),
        "vertical_restitution_estimate": vertical_restitution(
            pre_velocity_display, post_velocity_display, gravity_display_mps2
        ),
        "points": len(rows),
        "frame_start": int(rows[0]["frame_id"]),
        "frame_end": int(rows[-1]["frame_id"]),
        "observed_min_height_frame": int(rows[min_height_index]["frame_id"]),
        "observed_min_height_timestamp": float(rows[min_height_index]["timestamp"]),
        "observed_min_height_display_m": float(display_points[min_height_index, 2]),
        "rms_residual_camera_m": round_list(np.sqrt(np.mean(residuals_camera * residuals_camera, axis=0)), 6),
        "rms_residual_display_m": round_list(np.sqrt(np.mean(residuals_display * residuals_display, axis=0)), 6),
        "rms_residual_total_m": float(math.sqrt(np.mean(np.sum(residuals_display * residuals_display, axis=1)))),
        "max_residual_total_m": float(np.max(np.linalg.norm(residuals_display, axis=1))),
        "pre_bounce_rms_residual_total_m": residual_rms_total(residuals_display[pre_mask]),
        "post_bounce_rms_residual_total_m": residual_rms_total(residuals_display[post_mask]),
        "search": search_info,
        "top_bounce_candidates": top_candidates,
        "segments": [
            {
                "segment_id": "pre_bounce",
                "segment_label": "before bounce",
                "points": int(np.count_nonzero(pre_mask)),
                "frame_start": int(rows[0]["frame_id"]),
                "frame_end": int(math.floor(frame_float)),
                "rms_residual_total_m": residual_rms_total(residuals_display[pre_mask]),
            },
            {
                "segment_id": "post_bounce",
                "segment_label": "after bounce",
                "points": int(np.count_nonzero(post_mask)),
                "frame_start": int(math.ceil(frame_float)),
                "frame_end": int(rows[-1]["frame_id"]),
                "rms_residual_total_m": residual_rms_total(residuals_display[post_mask]),
            },
        ],
    }
    return fit_rows, summary, residual_rows


def rows_to_display_points(rows: list[dict[str, object]]) -> np.ndarray:
    return np.array(
        [[float(row["x3d"]), float(row["z3d"]), -float(row["y3d"])] for row in rows],
        dtype=np.float64,
    )


def gravity_vector_display(gravity_mps2: float) -> np.ndarray:
    return np.array([0.0, 0.0, -float(gravity_mps2)], dtype=np.float64)


def choose_gravity_display_vector(
    *,
    times: np.ndarray,
    frames: np.ndarray,
    display_points: np.ndarray,
    gravity_mps2: float,
    gravity_mode: str,
    search_steps: int,
    min_side_points: int,
    iterations: int,
) -> tuple[np.ndarray, dict[str, object]]:
    if gravity_mode == "display-vertical":
        gravity = gravity_vector_display(gravity_mps2)
        return gravity, {
            "method": "forced display vertical",
            "gravity_display_mps2": round_list(gravity, 6),
        }

    free = estimate_bounce_by_free_acceleration(
        times=times,
        frames=frames,
        display_points=display_points,
        search_steps=search_steps,
        min_side_points=min_side_points,
    )
    gravity = normalize_gravity_display_vector(free["acceleration_display_mps2"], gravity_mps2)
    history = [
        {
            "stage": "free-acceleration",
            "bounce_frame_float": round(float(free["frame_float"]), 3),
            "rms_residual_total_m": round(float(free["rms_residual_total_m"]), 6),
            "free_acceleration_display_mps2": round_list(free["acceleration_display_mps2"], 6),
            "normalized_gravity_display_mps2": round_list(gravity, 6),
        }
    ]

    for iteration in range(max(0, iterations)):
        fixed, _, _ = estimate_bounce_by_fixed_gravity(
            times=times,
            frames=frames,
            display_points=display_points,
            gravity_display_mps2=gravity,
            search_steps=search_steps,
            min_side_points=min_side_points,
        )
        free_at_fixed = solve_piecewise_free_acceleration(
            times=times,
            display_points=display_points,
            bounce_time=float(fixed["timestamp"]),
            min_side_points=min_side_points,
        )
        if free_at_fixed is None:
            break
        new_gravity = normalize_gravity_display_vector(free_at_fixed["acceleration_display_mps2"], gravity_mps2)
        history.append(
            {
                "stage": f"refine-{iteration + 1}",
                "bounce_frame_float": round(float(np.interp(float(fixed["timestamp"]), times, frames)), 3),
                "fixed_rms_residual_total_m": round(float(fixed["rms_residual_total_m"]), 6),
                "free_acceleration_display_mps2": round_list(free_at_fixed["acceleration_display_mps2"], 6),
                "normalized_gravity_display_mps2": round_list(new_gravity, 6),
            }
        )
        if float(np.linalg.norm(new_gravity - gravity)) < 1e-4:
            gravity = new_gravity
            break
        gravity = new_gravity

    return gravity, {
        "method": "fixed magnitude, direction estimated from piecewise bounce acceleration",
        "iterations_requested": int(iterations),
        "history": history,
    }


def normalize_gravity_display_vector(acceleration: np.ndarray, gravity_mps2: float) -> np.ndarray:
    norm = float(np.linalg.norm(acceleration))
    if norm < 1e-9:
        return gravity_vector_display(gravity_mps2)
    gravity = acceleration / norm * float(gravity_mps2)
    if gravity[2] > 0.0:
        gravity = -gravity
    return gravity.astype(np.float64)


def estimate_bounce_by_free_acceleration(
    *,
    times: np.ndarray,
    frames: np.ndarray,
    display_points: np.ndarray,
    search_steps: int,
    min_side_points: int,
) -> dict[str, object]:
    lower, upper = bounce_search_bounds(times, min_side_points)
    global_lower = lower
    global_upper = upper
    best: dict[str, object] | None = None
    stage_steps = max(80, search_steps)

    for _stage in range(4):
        for bounce_time in np.linspace(lower, upper, stage_steps):
            solved = solve_piecewise_free_acceleration(
                times=times,
                display_points=display_points,
                bounce_time=float(bounce_time),
                min_side_points=min_side_points,
            )
            if solved is None:
                continue
            if best is None or float(solved["rms_residual_total_m"]) < float(best["rms_residual_total_m"]):
                best = solved

        if best is None:
            break
        step = (upper - lower) / max(stage_steps - 1, 1)
        center = float(best["timestamp"])
        lower = max(global_lower, center - 2.2 * step)
        upper = min(global_upper, center + 2.2 * step)
        stage_steps = 121

    if best is None:
        raise ValueError("Could not estimate a free-acceleration bounce time from the selected trajectory.")
    best["frame_float"] = float(np.interp(float(best["timestamp"]), times, frames))
    return best


def solve_piecewise_free_acceleration(
    *,
    times: np.ndarray,
    display_points: np.ndarray,
    bounce_time: float,
    min_side_points: int,
) -> dict[str, object] | None:
    tau = times - bounce_time
    if np.count_nonzero(tau < 0.0) < min_side_points or np.count_nonzero(tau > 0.0) < min_side_points:
        return None
    design = np.column_stack(
        [
            np.ones_like(tau),
            np.where(tau <= 0.0, tau, 0.0),
            np.where(tau >= 0.0, tau, 0.0),
            0.5 * tau * tau,
        ]
    )
    if np.linalg.matrix_rank(design) < 4:
        return None
    coeffs, _, _, _ = np.linalg.lstsq(design, display_points, rcond=None)
    predicted = design @ coeffs
    residuals = display_points - predicted
    return {
        "timestamp": float(bounce_time),
        "coeffs": coeffs,
        "predicted_display": predicted,
        "acceleration_display_mps2": coeffs[3],
        "rms_residual_total_m": residual_rms_total(residuals),
        "max_residual_total_m": float(np.max(np.linalg.norm(residuals, axis=1))),
    }


def solve_piecewise_fixed_gravity(
    times: np.ndarray,
    display_points: np.ndarray,
    bounce_time: float,
    gravity_display_mps2: np.ndarray,
    min_side_points: int,
) -> dict[str, object] | None:
    tau = times - bounce_time
    if np.count_nonzero(tau < 0.0) < min_side_points or np.count_nonzero(tau > 0.0) < min_side_points:
        return None

    design = np.column_stack(
        [
            np.ones_like(tau),
            np.where(tau <= 0.0, tau, 0.0),
            np.where(tau >= 0.0, tau, 0.0),
        ]
    )
    if np.linalg.matrix_rank(design) < 3:
        return None

    target = display_points - 0.5 * tau[:, None] * tau[:, None] * gravity_display_mps2[None, :]
    coeffs, _, _, _ = np.linalg.lstsq(design, target, rcond=None)
    predicted_display = predict_fixed_gravity_bounce_display(times, bounce_time, coeffs, gravity_display_mps2)
    residuals = display_points - predicted_display
    return {
        "timestamp": float(bounce_time),
        "coeffs": coeffs,
        "predicted_display": predicted_display,
        "rms_residual_total_m": residual_rms_total(residuals),
        "max_residual_total_m": float(np.max(np.linalg.norm(residuals, axis=1))),
    }


def estimate_bounce_by_fixed_gravity(
    *,
    times: np.ndarray,
    frames: np.ndarray,
    display_points: np.ndarray,
    gravity_display_mps2: np.ndarray,
    search_steps: int,
    min_side_points: int,
) -> tuple[dict[str, object], list[dict[str, object]], dict[str, object]]:
    lower, upper = bounce_search_bounds(times, min_side_points)
    global_lower = lower
    global_upper = upper
    best: dict[str, object] | None = None
    candidate_summaries: list[dict[str, object]] = []
    stage_steps = max(80, search_steps)

    for _stage in range(4):
        candidates = np.linspace(lower, upper, stage_steps)
        for bounce_time in candidates:
            solved = solve_piecewise_fixed_gravity(
                times, display_points, float(bounce_time), gravity_display_mps2, min_side_points
            )
            if solved is None:
                continue
            score = float(solved["rms_residual_total_m"])
            frame_float = float(np.interp(float(bounce_time), times, frames))
            candidate_summaries.append(
                {
                    "timestamp": round(float(bounce_time), 6),
                    "frame_float": round(frame_float, 3),
                    "rms_residual_total_m": round(score, 6),
                    "pre_points": int(np.count_nonzero(times < bounce_time)),
                    "post_points": int(np.count_nonzero(times > bounce_time)),
                }
            )
            if best is None or score < float(best["rms_residual_total_m"]):
                best = solved

        if best is None:
            break
        step = (upper - lower) / max(stage_steps - 1, 1)
        center = float(best["timestamp"])
        lower = max(global_lower, center - 2.2 * step)
        upper = min(global_upper, center + 2.2 * step)
        stage_steps = 121

    if best is None:
        raise ValueError("Could not estimate a bounce time from the selected trajectory.")

    top_candidates = dedupe_candidate_summaries(candidate_summaries)[:10]
    search_info = {
        "method": "continuous grid refinement minimizing all-point fixed-gravity residual",
        "search_steps_requested": int(search_steps),
        "min_side_points": int(min_side_points),
        "timestamp_start": float(global_lower),
        "timestamp_end": float(global_upper),
        "frame_start": float(np.interp(global_lower, times, frames)),
        "frame_end": float(np.interp(global_upper, times, frames)),
    }
    return best, top_candidates, search_info


def bounce_search_bounds(times: np.ndarray, min_side_points: int) -> tuple[float, float]:
    if len(times) < min_side_points * 2:
        raise ValueError(f"Need at least {min_side_points * 2} points for bounce search.")
    dt = float(np.median(np.diff(times))) if len(times) > 1 else 1.0 / 30.0
    margin = max(1e-6, dt * 0.05)
    lower = float(times[min_side_points - 1] + margin)
    upper = float(times[-min_side_points] - margin)
    if lower >= upper:
        lower = float(times[1] + margin)
        upper = float(times[-2] - margin)
    if lower >= upper:
        raise ValueError("Selected trajectory is too short for bounce search.")
    return lower, upper


def dedupe_candidate_summaries(candidates: list[dict[str, object]]) -> list[dict[str, object]]:
    by_frame: dict[float, dict[str, object]] = {}
    for candidate in candidates:
        key = round(float(candidate["frame_float"]), 2)
        previous = by_frame.get(key)
        if previous is None or float(candidate["rms_residual_total_m"]) < float(previous["rms_residual_total_m"]):
            by_frame[key] = candidate
    return sorted(by_frame.values(), key=lambda item: float(item["rms_residual_total_m"]))


def predict_fixed_gravity_bounce_display(
    times: np.ndarray,
    bounce_time: float,
    coeffs: np.ndarray,
    gravity_display_mps2: np.ndarray,
) -> np.ndarray:
    tau = times - bounce_time
    design = np.column_stack(
        [
            np.ones_like(tau),
            np.where(tau <= 0.0, tau, 0.0),
            np.where(tau >= 0.0, tau, 0.0),
        ]
    )
    return design @ coeffs + 0.5 * tau[:, None] * tau[:, None] * gravity_display_mps2[None, :]


def sample_fixed_gravity_bounce(
    *,
    start_time: float,
    end_time: float,
    bounce_time: float,
    coeffs: np.ndarray,
    gravity_display_mps2: np.ndarray,
    samples: int,
) -> list[dict[str, object]]:
    total_span = max(end_time - start_time, 1e-9)
    pre_span = max(bounce_time - start_time, 0.0)
    pre_samples = max(35, int(round(samples * pre_span / total_span)))
    post_samples = max(35, samples - pre_samples + 1)
    gravity_vec = gravity_display_mps2
    fit_rows: list[dict[str, object]] = []
    for segment_id, segment_label, segment_times, velocity0 in [
        ("pre_bounce", "before bounce", np.linspace(start_time, bounce_time, pre_samples), coeffs[1]),
        ("post_bounce", "after bounce", np.linspace(bounce_time, end_time, post_samples), coeffs[2]),
    ]:
        points_display = predict_fixed_gravity_bounce_display(segment_times, bounce_time, coeffs, gravity_display_mps2)
        tau = segment_times - bounce_time
        velocities_display = velocity0[None, :] + tau[:, None] * gravity_vec[None, :]
        for timestamp, rel_dt, point_display, velocity_display in zip(
            segment_times, tau, points_display, velocities_display, strict=True
        ):
            point_camera = display_point_to_camera(point_display)
            velocity_camera = display_velocity_to_camera(velocity_display)
            fit_rows.append(
                {
                    "segment_id": segment_id,
                    "segment_label": segment_label,
                    "timestamp": round(float(timestamp), 6),
                    "dt": round(float(rel_dt), 6),
                    "x_fit": round(float(point_camera[0]), 6),
                    "y_fit": round(float(point_camera[1]), 6),
                    "z_fit": round(float(point_camera[2]), 6),
                    "vx_fit": round(float(velocity_camera[0]), 6),
                    "vy_fit": round(float(velocity_camera[1]), 6),
                    "vz_fit": round(float(velocity_camera[2]), 6),
                    "speed_fit_mps": round(float(np.linalg.norm(velocity_camera)), 6),
                }
            )
    return fit_rows


def residual_rows_fixed_gravity_bounce(
    rows: list[dict[str, object]],
    bounce_time: float,
    coeffs: np.ndarray,
    gravity_display_mps2: np.ndarray,
) -> list[dict[str, object]]:
    times = np.array([float(row["timestamp"]) for row in rows], dtype=np.float64)
    obs_camera = np.array([[float(row["x3d"]), float(row["y3d"]), float(row["z3d"])] for row in rows])
    obs_display = rows_to_display_points(rows)
    pred_display = predict_fixed_gravity_bounce_display(times, bounce_time, coeffs, gravity_display_mps2)
    pred_camera = np.array([display_point_to_camera(point) for point in pred_display], dtype=np.float64)
    residual_camera = obs_camera - pred_camera
    residual_display = obs_display - pred_display
    output_rows: list[dict[str, object]] = []
    for row, timestamp, pred, err_cam, err_display in zip(
        rows, times, pred_camera, residual_camera, residual_display, strict=True
    ):
        output_rows.append(
            {
                "frame_id": int(row["frame_id"]),
                "timestamp": round(float(timestamp), 6),
                "side": "pre_bounce" if timestamp <= bounce_time else "post_bounce",
                "x_obs": round(float(row["x3d"]), 6),
                "y_obs": round(float(row["y3d"]), 6),
                "z_obs": round(float(row["z3d"]), 6),
                "x_fit": round(float(pred[0]), 6),
                "y_fit": round(float(pred[1]), 6),
                "z_fit": round(float(pred[2]), 6),
                "error_x_m": round(float(err_cam[0]), 6),
                "error_y_m": round(float(err_cam[1]), 6),
                "error_z_m": round(float(err_cam[2]), 6),
                "error_total_m": round(float(np.linalg.norm(err_cam)), 6),
                "error_height_m": round(float(err_display[2]), 6),
                "reprojection_error_px": round(float(row["reprojection_error_px"]), 6),
            }
        )
    return output_rows


def display_point_to_camera(point_display: np.ndarray) -> np.ndarray:
    return np.array([point_display[0], -point_display[2], point_display[1]], dtype=np.float64)


def display_velocity_to_camera(velocity_display: np.ndarray) -> np.ndarray:
    return np.array([velocity_display[0], -velocity_display[2], velocity_display[1]], dtype=np.float64)


def display_residuals_to_camera(residuals_display: np.ndarray) -> np.ndarray:
    return np.column_stack([residuals_display[:, 0], -residuals_display[:, 2], residuals_display[:, 1]])


def residual_rms_total(residuals: np.ndarray) -> float:
    if residuals.size == 0:
        return 0.0
    return float(math.sqrt(np.mean(np.sum(residuals * residuals, axis=1))))


def vertical_restitution(
    pre_velocity_display: np.ndarray,
    post_velocity_display: np.ndarray,
    gravity_display_mps2: np.ndarray,
) -> float | None:
    gravity_norm = float(np.linalg.norm(gravity_display_mps2))
    if gravity_norm < 1e-9:
        return None
    up_axis = -gravity_display_mps2 / gravity_norm
    vin = float(np.dot(pre_velocity_display, up_axis))
    vout = float(np.dot(post_velocity_display, up_axis))
    if vin >= 0.0 or vout <= 0.0:
        return None
    return float(vout / -vin)


def round_list(values: np.ndarray, digits: int) -> list[float]:
    return [round(float(value), digits) for value in values]


def fit_constant_acceleration(
    rows: list[dict[str, object]],
    samples: int,
    segment_id: str,
    segment_label: str,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    if len(rows) < 3:
        raise ValueError("Need at least 3 points for a constant-acceleration fit.")
    times = np.array([float(row["timestamp"]) for row in rows], dtype=np.float64)
    t0 = float(times[0])
    dt = times - t0
    points = np.array([[float(row["x3d"]), float(row["y3d"]), float(row["z3d"])] for row in rows], dtype=np.float64)
    design = np.column_stack([np.ones_like(dt), dt, 0.5 * dt * dt])
    coeffs, _, _, _ = np.linalg.lstsq(design, points, rcond=None)
    predicted = design @ coeffs
    residuals = points - predicted
    rms = np.sqrt(np.mean(residuals * residuals, axis=0))

    sample_count = max(samples, len(rows))
    fit_times = np.linspace(float(times[0]), float(times[-1]), sample_count)
    fit_dt = fit_times - t0
    fit_design = np.column_stack([np.ones_like(fit_dt), fit_dt, 0.5 * fit_dt * fit_dt])
    fit_points = fit_design @ coeffs
    fit_velocities = coeffs[1] + fit_dt[:, None] * coeffs[2]
    fit_rows = []
    for timestamp, rel_dt, point, velocity in zip(fit_times, fit_dt, fit_points, fit_velocities, strict=True):
        fit_rows.append(
            {
                "segment_id": segment_id,
                "segment_label": segment_label,
                "timestamp": round(float(timestamp), 6),
                "dt": round(float(rel_dt), 6),
                "x_fit": round(float(point[0]), 6),
                "y_fit": round(float(point[1]), 6),
                "z_fit": round(float(point[2]), 6),
                "vx_fit": round(float(velocity[0]), 6),
                "vy_fit": round(float(velocity[1]), 6),
                "vz_fit": round(float(velocity[2]), 6),
                "speed_fit_mps": round(float(np.linalg.norm(velocity)), 6),
            }
        )
    summary = {
        "model": "camera-frame constant-acceleration fit: p(t)=p0+v0*dt+0.5*a*dt^2",
        "segment_id": segment_id,
        "segment_label": segment_label,
        "frame_start": int(rows[0]["frame_id"]),
        "frame_end": int(rows[-1]["frame_id"]),
        "points": len(rows),
        "t0": t0,
        "p0_m": [float(value) for value in coeffs[0]],
        "v0_mps": [float(value) for value in coeffs[1]],
        "a_mps2": [float(value) for value in coeffs[2]],
        "rms_residual_m": [float(value) for value in rms],
        "rms_residual_total_m": float(math.sqrt(np.mean(np.sum(residuals * residuals, axis=1)))),
    }
    return fit_rows, summary


def write_trajectory_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def write_fit_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIT_FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def write_residual_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=RESIDUAL_FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    raise SystemExit(main())
