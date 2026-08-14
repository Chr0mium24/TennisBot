#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from run_stereo_video_trajectory_report import (  # noqa: E402
    emit_progress,
    relpath,
    report_fit,
    report_frame,
    select_rows,
)
from stereo_eval_geometry import load_calibration  # noqa: E402
from stereo_yolo_labels_trajectory import (  # noqa: E402
    add_velocities,
    build_fit,
    label_pair_left_frame_ids,
    preprocess_trajectory_rows,
    read_labels,
    triangulate_label_pairs,
    video_size_and_fps,
    write_fit_csv,
    write_residual_csv,
    write_trajectory_csv,
)


def main() -> int:
    args = parse_args()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    left_video = Path(args.left_video).resolve()
    right_video = Path(args.right_video).resolve()
    calibration_path = Path(args.calibration).resolve()
    left_labels_dir = Path(args.left_labels).resolve()
    right_labels_dir = Path(args.right_labels).resolve()

    calib = load_calibration(calibration_path)
    left_size, fps = video_size_and_fps(left_video, args.fps)
    right_size, right_fps = video_size_and_fps(right_video, args.fps)
    fps = float(args.fps or fps or right_fps or 30.0)

    left_prefix = args.left_prefix or left_video.stem
    right_prefix = args.right_prefix or right_video.stem
    emit_progress("loading_labels", 0, 1, 0, "reading yolo label files")
    left_points = read_labels(left_labels_dir, left_prefix, left_size, args.class_id)
    right_points = read_labels(right_labels_dir, right_prefix, right_size, args.class_id)

    common_frames = label_pair_left_frame_ids(left_points, right_points, args.right_frame_offset)
    rows = triangulate_label_pairs(common_frames, left_points, right_points, calib, fps, args.right_frame_offset)
    if not rows:
        raise RuntimeError("No valid stereo label pairs found for the selected videos.")

    add_velocities(rows, fps)
    all_csv = output_dir / "trajectory_yolo_video_all.csv"
    write_trajectory_csv(all_csv, rows)

    selected_rows = select_rows(rows, args.select, args.frame_start, args.frame_end)
    selected_rows, preprocess_summary = preprocess_trajectory_rows(selected_rows, args, fps)
    selected_csv = output_dir / "trajectory_yolo_video_main.csv"
    write_trajectory_csv(selected_csv, selected_rows)

    fit_csv = output_dir / "trajectory_yolo_video_main_ballistic_fit.csv"
    fit_json = fit_csv.with_suffix(".json")
    residual_csv = output_dir / "trajectory_yolo_video_main_fit_residuals.csv"
    fit_rows, fit_summary, residual_rows = fit_selected_rows(selected_rows, args, calib)
    write_fit_csv(fit_csv, fit_rows)
    if residual_rows:
        write_residual_csv(residual_csv, residual_rows)
        fit_summary["residual_csv"] = str(residual_csv)
    fit_summary.update(
        {
            "source_csv": str(selected_csv),
            "all_csv": str(all_csv),
            "calibration": str(calibration_path),
            "left_video": str(left_video),
            "right_video": str(right_video),
            "left_labels": str(left_labels_dir),
            "right_labels": str(right_labels_dir),
            "left_prefix": left_prefix,
            "right_prefix": right_prefix,
            "right_frame_offset": args.right_frame_offset,
            "common_labeled_frames": len(common_frames),
            "valid_triangulated_frames": len(rows),
            "selected_frames": [int(row["frame_id"]) for row in selected_rows],
            "preprocess": preprocess_summary,
        }
    )
    fit_json.write_text(json.dumps(fit_summary, indent=2), encoding="utf-8")

    report = build_report(
        args=args,
        left_video=left_video,
        right_video=right_video,
        calibration_path=calibration_path,
        fps=fps,
        left_size=left_size,
        right_size=right_size,
        left_points=left_points,
        right_points=right_points,
        common_frames=common_frames,
        rows=selected_rows,
        all_rows=rows,
        fit_rows=fit_rows,
        fit_summary=fit_summary,
        output_dir=output_dir,
        all_csv=all_csv,
        selected_csv=selected_csv,
        fit_csv=fit_csv,
        fit_json=fit_json,
        residual_csv=residual_csv if residual_rows else None,
    )
    (output_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (output_dir / "summary.json").write_text(json.dumps(report["summary"], indent=2), encoding="utf-8")

    emit_progress("complete", len(common_frames), len(common_frames), len(rows), "report ready")
    print(f"REPORT_JSON={output_dir / 'report.json'}", flush=True)
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a workstation trajectory report from existing stereo YOLO labels.")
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
    parser.add_argument("--frame-start", type=int, default=0)
    parser.add_argument("--frame-end", type=int, default=0)
    parser.add_argument("--select", choices=["longest", "all", "range"], default="longest")
    parser.add_argument("--fit-samples", type=int, default=220)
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


def fit_selected_rows(
    rows: list[dict[str, object]],
    args: argparse.Namespace,
    calib: dict[str, Any],
) -> tuple[list[dict[str, object]], dict[str, object], list[dict[str, object]]]:
    try:
        return build_fit(rows, args, calib)
    except ValueError as exc:
        if args.fit_mode == "single":
            raise
        fallback = argparse.Namespace(**{**vars(args), "fit_mode": "single"})
        fit_rows, summary, residuals = build_fit(rows, fallback, calib)
        summary["fallback_reason"] = str(exc)
        summary["requested_fit_mode"] = args.fit_mode
        return fit_rows, summary, residuals


def build_report(
    *,
    args: argparse.Namespace,
    left_video: Path,
    right_video: Path,
    calibration_path: Path,
    fps: float,
    left_size: tuple[int, int],
    right_size: tuple[int, int],
    left_points: dict[int, Any],
    right_points: dict[int, Any],
    common_frames: list[int],
    rows: list[dict[str, object]],
    all_rows: list[dict[str, object]],
    fit_rows: list[dict[str, object]],
    fit_summary: dict[str, object],
    output_dir: Path,
    all_csv: Path,
    selected_csv: Path,
    fit_csv: Path,
    fit_json: Path,
    residual_csv: Path | None,
) -> dict[str, Any]:
    repo_root = Path.cwd().resolve()
    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "fps": fps,
        "processed_frames": len(common_frames),
        "valid_triangulated_frames": len(all_rows),
        "selected_frames": len(rows),
        "left_only_detections": max(0, len(left_points) - len(common_frames)),
        "right_only_detections": max(0, len(right_points) - len(common_frames)),
        "match_rate": round(len(common_frames) / max(max(len(left_points), len(right_points), 1), 1), 4),
        "fit_mode": fit_summary.get("fit_mode"),
        "requested_fit_mode": args.fit_mode,
        "gravity_mps2": args.gravity_mps2,
        "bounce_frame": fit_summary.get("bounce_frame"),
        "bounce_timestamp": fit_summary.get("bounce_timestamp"),
        "bounce_position_camera_m": fit_summary.get("bounce_position_camera_m"),
        "preprocess": fit_summary.get("preprocess"),
        "source_mode": "labels",
    }
    return {
        "version": 1,
        "summary": summary,
        "videos": {
            "left": {"path": relpath(left_video, repo_root), "frames": 0, "fps": fps, "width": left_size[0], "height": left_size[1], "duration": 0.0},
            "right": {"path": relpath(right_video, repo_root), "frames": 0, "fps": fps, "width": right_size[0], "height": right_size[1], "duration": 0.0},
        },
        "inputs": {
            "source_mode": "labels",
            "left_labels": relpath(Path(args.left_labels), repo_root),
            "right_labels": relpath(Path(args.right_labels), repo_root),
            "left_prefix": args.left_prefix or left_video.stem,
            "right_prefix": args.right_prefix or right_video.stem,
            "right_frame_offset": args.right_frame_offset,
            "calibration": relpath(calibration_path, repo_root),
            "class_id": args.class_id,
            "frame_start": args.frame_start,
            "frame_end": args.frame_end,
            "select": args.select,
            "preprocess_mode": args.preprocess_mode,
            "max_reprojection_error_px": args.max_reprojection_error_px,
        },
        "all_frames": [report_frame(row) for row in all_rows],
        "frames": [report_frame(row) for row in rows],
        "fit": [report_fit(row) for row in fit_rows],
        "fit_meta": fit_summary,
        "outputs": {
            "dir": relpath(output_dir, repo_root),
            "all_csv": relpath(all_csv, repo_root),
            "selected_csv": relpath(selected_csv, repo_root),
            "fit_csv": relpath(fit_csv, repo_root),
            "fit_json": relpath(fit_json, repo_root),
            "residual_csv": None if residual_csv is None else relpath(residual_csv, repo_root),
        },
    }


if __name__ == "__main__":
    raise SystemExit(main())
