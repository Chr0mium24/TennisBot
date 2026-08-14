#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from stereo_eval_geometry import (  # noqa: E402
    load_calibration,
    reprojection_error,
    symmetric_epipolar_error,
    triangulate_raw,
    valid_depth,
)
from stereo_yolo_labels_trajectory import (  # noqa: E402
    add_velocities,
    build_fit,
    consecutive_runs,
    preprocess_trajectory_rows,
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
    left_model = Path(args.left_model).resolve()
    right_model = Path(args.right_model).resolve()
    calibration_path = Path(args.calibration).resolve()

    calib = load_calibration(calibration_path)
    left_info = video_info(left_video, args.fps)
    right_info = video_info(right_video, args.fps)
    fps = float(args.fps or left_info["fps"] or right_info["fps"] or 30.0)
    frame_start = max(0, int(args.frame_start))
    frame_end = int(args.frame_end) if args.frame_end > 0 else min(left_info["frames"], right_info["frames"]) - 1
    if args.max_frames > 0:
        frame_end = min(frame_end, frame_start + args.stride * (args.max_frames - 1))
    if frame_end < frame_start:
        raise ValueError("frame end must be >= frame start")

    emit_progress("loading_models", 0, estimated_steps(frame_start, frame_end, args.stride), 0, "loading yolo models")
    left_detector = build_yolo_model(left_model)
    right_detector = build_yolo_model(right_model)

    rows, left_only, right_only, processed, frame_offset_summary = run_detection_and_triangulation(
        left_video=left_video,
        right_video=right_video,
        left_model=left_detector,
        right_model=right_detector,
        calib=calib,
        fps=fps,
        frame_start=frame_start,
        frame_end=frame_end,
        stride=max(1, args.stride),
        conf=max(0.0, args.confidence),
        class_id=args.class_id,
        imgsz=args.imgsz,
        device=args.device or None,
        right_frame_offset=args.right_frame_offset,
        auto_frame_offset_search_radius=args.auto_frame_offset_search_radius,
    )
    if not rows:
        raise RuntimeError("YOLO did not produce any valid triangulated stereo ball frames.")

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
            "left_model": str(left_model),
            "right_model": str(right_model),
            "processed_frames": processed,
            "valid_triangulated_frames": len(rows),
            "selected_frames": [int(row["frame_id"]) for row in selected_rows],
            "frame_offset": frame_offset_summary,
            "preprocess": preprocess_summary,
        }
    )
    fit_json.write_text(json.dumps(fit_summary, indent=2), encoding="utf-8")

    report = build_report(
        args=args,
        left_video=left_video,
        right_video=right_video,
        left_model=left_model,
        right_model=right_model,
        calibration_path=calibration_path,
        fps=fps,
        left_info=left_info,
        right_info=right_info,
        processed=processed,
        left_only=left_only,
        right_only=right_only,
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
        frame_offset_summary=frame_offset_summary,
    )
    (output_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (output_dir / "summary.json").write_text(json.dumps(report["summary"], indent=2), encoding="utf-8")

    emit_progress("complete", processed, processed, len(rows), "report ready")
    print(f"REPORT_JSON={output_dir / 'report.json'}", flush=True)
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a workstation trajectory report from two stereo videos with YOLO.")
    parser.add_argument("--left-video", required=True)
    parser.add_argument("--right-video", required=True)
    parser.add_argument("--calibration", required=True)
    parser.add_argument("--left-model", required=True)
    parser.add_argument("--right-model", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--class-id", type=int, default=0)
    parser.add_argument("--imgsz", type=int, default=0)
    parser.add_argument("--device", default="")
    parser.add_argument("--fps", type=float, default=0.0)
    parser.add_argument("--frame-start", type=int, default=0)
    parser.add_argument("--frame-end", type=int, default=0)
    parser.add_argument("--stride", type=int, default=1)
    parser.add_argument("--max-frames", type=int, default=0)
    parser.add_argument(
        "--right-frame-offset",
        type=int,
        default=0,
        help="Pair left frame N with right frame N+offset. Positive values use later right-camera frames.",
    )
    parser.add_argument(
        "--auto-frame-offset-search-radius",
        type=int,
        default=0,
        help="Search offsets in [-radius, radius] and choose the best stereo geometry before triangulation.",
    )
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


def build_yolo_model(model_path: Path):
    try:
        from ultralytics import YOLO
    except ImportError as exc:  # pragma: no cover - depends on optional package.
        raise RuntimeError("ultralytics is required for video trajectory reports") from exc
    return YOLO(str(model_path))


def video_info(video_path: Path, fps_override: float) -> dict[str, Any]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {video_path}")
    try:
        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(fps_override or cap.get(cv2.CAP_PROP_FPS) or 0.0)
        width = int(round(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0))
        height = int(round(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0))
        duration = frames / fps if frames > 0 and fps > 0 else 0.0
        return {"frames": frames, "fps": fps, "width": width, "height": height, "duration": duration}
    finally:
        cap.release()


def run_detection_and_triangulation(
    *,
    left_video: Path,
    right_video: Path,
    left_model: Any,
    right_model: Any,
    calib: dict[str, np.ndarray],
    fps: float,
    frame_start: int,
    frame_end: int,
    stride: int,
    conf: float,
    class_id: int,
    imgsz: int,
    device: str | None,
    right_frame_offset: int,
    auto_frame_offset_search_radius: int,
) -> tuple[list[dict[str, object]], int, int, int, dict[str, object]]:
    if right_frame_offset != 0 or auto_frame_offset_search_radius > 0:
        return run_detection_and_triangulation_with_offset(
            left_video=left_video,
            right_video=right_video,
            left_model=left_model,
            right_model=right_model,
            calib=calib,
            fps=fps,
            frame_start=frame_start,
            frame_end=frame_end,
            stride=stride,
            conf=conf,
            class_id=class_id,
            imgsz=imgsz,
            device=device,
            requested_right_frame_offset=right_frame_offset,
            auto_frame_offset_search_radius=auto_frame_offset_search_radius,
        )

    left_cap = cv2.VideoCapture(str(left_video))
    right_cap = cv2.VideoCapture(str(right_video))
    if not left_cap.isOpened():
        raise RuntimeError(f"Cannot open left video: {left_video}")
    if not right_cap.isOpened():
        raise RuntimeError(f"Cannot open right video: {right_video}")

    total = estimated_steps(frame_start, frame_end, stride)
    rows: list[dict[str, object]] = []
    left_only = 0
    right_only = 0
    processed = 0

    try:
        left_cap.set(cv2.CAP_PROP_POS_FRAMES, frame_start)
        right_cap.set(cv2.CAP_PROP_POS_FRAMES, frame_start)
        frame_id = frame_start
        while frame_id <= frame_end:
            left_ok, left_frame = left_cap.read()
            right_ok, right_frame = right_cap.read()
            if not left_ok or not right_ok:
                break

            left_det = detect_best(left_model, left_frame, conf, class_id, imgsz, device)
            right_det = detect_best(right_model, right_frame, conf, class_id, imgsz, device)
            if left_det and not right_det:
                left_only += 1
            if right_det and not left_det:
                right_only += 1
            if left_det and right_det:
                row = triangulate_detection_pair(frame_id, fps, left_det, right_det, calib)
                if row is not None:
                    rows.append(row)

            processed += 1
            if processed == 1 or processed % 5 == 0:
                emit_progress("detecting", processed, total, len(rows), f"frame {frame_id}")
            skipped = 0
            for _ in range(stride - 1):
                if frame_id + skipped + 1 > frame_end:
                    break
                left_ok = left_cap.grab()
                right_ok = right_cap.grab()
                if not left_ok or not right_ok:
                    frame_id = frame_end + 1
                    break
                skipped += 1
            frame_id += stride
    finally:
        left_cap.release()
        right_cap.release()

    return rows, left_only, right_only, processed, {
        "mode": "fixed",
        "requested_right_frame_offset": 0,
        "selected_right_frame_offset": 0,
        "candidates": [],
    }


def run_detection_and_triangulation_with_offset(
    *,
    left_video: Path,
    right_video: Path,
    left_model: Any,
    right_model: Any,
    calib: dict[str, np.ndarray],
    fps: float,
    frame_start: int,
    frame_end: int,
    stride: int,
    conf: float,
    class_id: int,
    imgsz: int,
    device: str | None,
    requested_right_frame_offset: int,
    auto_frame_offset_search_radius: int,
) -> tuple[list[dict[str, object]], int, int, int, dict[str, object]]:
    frame_ids = list(range(frame_start, frame_end + 1, max(1, stride)))
    total = len(frame_ids)
    offset_candidates = (
        list(range(-auto_frame_offset_search_radius, auto_frame_offset_search_radius + 1))
        if auto_frame_offset_search_radius > 0
        else [requested_right_frame_offset]
    )
    right_frame_ids = sorted(
        {
            frame_id + offset
            for frame_id in frame_ids
            for offset in offset_candidates
            if frame_id + offset >= 0
        }
    )
    progress_total = total + len(right_frame_ids)
    emit_progress("detecting_left", 0, progress_total, 0, "detecting left video for frame offset pairing")
    left_detections = detect_video_frames(
        video_path=left_video,
        model=left_model,
        frame_ids=frame_ids,
        conf=conf,
        class_id=class_id,
        imgsz=imgsz,
        device=device,
        progress_base=0,
        progress_total=progress_total,
        progress_stage="detecting_left",
    )

    emit_progress("detecting_right", total, progress_total, 0, "detecting right video for frame offset pairing")
    right_detections = detect_video_frames(
        video_path=right_video,
        model=right_model,
        frame_ids=right_frame_ids,
        conf=conf,
        class_id=class_id,
        imgsz=imgsz,
        device=device,
        progress_base=total,
        progress_total=progress_total,
        progress_stage="detecting_right",
    )

    if auto_frame_offset_search_radius > 0:
        candidates = [
            score_frame_offset(frame_ids, left_detections, right_detections, calib, offset)
            for offset in offset_candidates
        ]
        selected = choose_frame_offset(candidates, requested_right_frame_offset)
        selected_offset = int(selected["offset"])
        mode = "auto"
    else:
        candidates = [score_frame_offset(frame_ids, left_detections, right_detections, calib, requested_right_frame_offset)]
        selected = candidates[0]
        selected_offset = requested_right_frame_offset
        mode = "fixed"

    rows, left_only, right_only = rows_for_frame_offset(
        frame_ids=frame_ids,
        left_detections=left_detections,
        right_detections=right_detections,
        calib=calib,
        fps=fps,
        right_frame_offset=selected_offset,
    )
    emit_progress("offset_selected", total, total, len(rows), f"right frame offset {selected_offset:+d}")
    return rows, left_only, right_only, total, {
        "mode": mode,
        "requested_right_frame_offset": int(requested_right_frame_offset),
        "selected_right_frame_offset": int(selected_offset),
        "candidates": candidates,
        "left_detections": sum(1 for item in left_detections.values() if item is not None),
        "right_detections": sum(1 for item in right_detections.values() if item is not None),
    }


def detect_video_frames(
    *,
    video_path: Path,
    model: Any,
    frame_ids: list[int],
    conf: float,
    class_id: int,
    imgsz: int,
    device: str | None,
    progress_base: int,
    progress_total: int,
    progress_stage: str,
) -> dict[int, dict[str, float] | None]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {video_path}")
    detections: dict[int, dict[str, float] | None] = {}
    try:
        for index, frame_id in enumerate(frame_ids, 1):
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_id)
            ok, frame = cap.read()
            detections[frame_id] = detect_best(model, frame, conf, class_id, imgsz, device) if ok else None
            processed = progress_base + index
            if index == 1 or index % 5 == 0 or index == len(frame_ids):
                matched = sum(1 for item in detections.values() if item is not None)
                emit_progress(progress_stage, processed, progress_total, matched, f"frame {frame_id}")
    finally:
        cap.release()
    return detections


def score_frame_offset(
    frame_ids: list[int],
    left_detections: dict[int, dict[str, float] | None],
    right_detections: dict[int, dict[str, float] | None],
    calib: dict[str, np.ndarray],
    offset: int,
) -> dict[str, object]:
    epipolar_errors: list[float] = []
    reprojection_errors: list[float] = []
    pair_count = 0
    valid_count = 0
    for frame_id in frame_ids:
        left = left_detections.get(frame_id)
        right = right_detections.get(frame_id + offset)
        if left is None or right is None:
            continue
        pair_count += 1
        left_xy = (left["x"], left["y"])
        right_xy = (right["x"], right["y"])
        epipolar_errors.append(symmetric_epipolar_error(calib["F"], left_xy, right_xy))
        point = triangulate_raw(calib, left_xy, right_xy)
        if point is not None and valid_depth(calib, point):
            valid_count += 1
            reprojection_errors.append(reprojection_error(calib, point, left_xy, right_xy))

    return {
        "offset": int(offset),
        "pairs": int(pair_count),
        "valid_triangulated": int(valid_count),
        "median_epipolar_error_px": round(median_or_inf(epipolar_errors), 6),
        "median_reprojection_error_px": round(median_or_inf(reprojection_errors), 6),
    }


def choose_frame_offset(candidates: list[dict[str, object]], requested_offset: int) -> dict[str, object]:
    if not candidates:
        return {
            "offset": int(requested_offset),
            "pairs": 0,
            "valid_triangulated": 0,
            "median_epipolar_error_px": math.inf,
            "median_reprojection_error_px": math.inf,
        }

    def key(candidate: dict[str, object]) -> tuple[int, float, float, int]:
        valid = int(candidate["valid_triangulated"])
        epipolar = float(candidate["median_epipolar_error_px"])
        reproj = float(candidate["median_reprojection_error_px"])
        offset_penalty = abs(int(candidate["offset"]) - requested_offset)
        return (-valid, epipolar, reproj, offset_penalty)

    return min(candidates, key=key)


def rows_for_frame_offset(
    *,
    frame_ids: list[int],
    left_detections: dict[int, dict[str, float] | None],
    right_detections: dict[int, dict[str, float] | None],
    calib: dict[str, np.ndarray],
    fps: float,
    right_frame_offset: int,
) -> tuple[list[dict[str, object]], int, int]:
    rows: list[dict[str, object]] = []
    left_only = 0
    right_only = 0
    for frame_id in frame_ids:
        left = left_detections.get(frame_id)
        right = right_detections.get(frame_id + right_frame_offset)
        if left and not right:
            left_only += 1
        if right and not left:
            right_only += 1
        if left and right:
            row = triangulate_detection_pair(
                frame_id,
                fps,
                left,
                right,
                calib,
                right_frame_id=frame_id + right_frame_offset,
            )
            if row is not None:
                rows.append(row)
    return rows, left_only, right_only


def median_or_inf(values: list[float]) -> float:
    finite = [value for value in values if math.isfinite(value)]
    if not finite:
        return math.inf
    return float(np.median(np.asarray(finite, dtype=np.float64)))


def detect_best(model: Any, frame: np.ndarray, conf: float, class_id: int, imgsz: int, device: str | None) -> dict[str, float] | None:
    kwargs: dict[str, Any] = {"source": frame, "conf": conf, "verbose": False}
    if imgsz > 0:
        kwargs["imgsz"] = imgsz
    if device:
        kwargs["device"] = device
    results = model.predict(**kwargs)
    if not results:
        return None
    boxes = getattr(results[0], "boxes", None)
    if boxes is None:
        return None

    candidates: list[dict[str, float]] = []
    for box in boxes:
        row_class = int(box.cls[0]) if getattr(box, "cls", None) is not None else -1
        if class_id >= 0 and row_class != class_id:
            continue
        confidence = float(box.conf[0])
        if confidence < conf:
            continue
        x1, y1, x2, y2 = [float(value) for value in box.xyxy[0]]
        candidates.append(
            {
                "class_id": float(row_class),
                "confidence": confidence,
                "x": (x1 + x2) * 0.5,
                "y": (y1 + y2) * 0.5,
                "w": max(0.0, x2 - x1),
                "h": max(0.0, y2 - y1),
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
            }
        )
    if not candidates:
        return None
    return max(candidates, key=lambda item: (item["confidence"], item["w"] * item["h"]))


def triangulate_detection_pair(
    frame_id: int,
    fps: float,
    left: dict[str, float],
    right: dict[str, float],
    calib: dict[str, np.ndarray],
    right_frame_id: int | None = None,
) -> dict[str, object] | None:
    left_xy = (left["x"], left["y"])
    right_xy = (right["x"], right["y"])
    point = triangulate_raw(calib, left_xy, right_xy)
    if point is None or not valid_depth(calib, point):
        return None
    epi = symmetric_epipolar_error(calib["F"], left_xy, right_xy)
    reproj = reprojection_error(calib, point, left_xy, right_xy)
    confidence = min(left["confidence"], right["confidence"])
    return {
        "frame_id": int(frame_id),
        "right_frame_id": int(frame_id if right_frame_id is None else right_frame_id),
        "timestamp": round(frame_id / fps, 6),
        "left_x": round(left["x"], 3),
        "left_y": round(left["y"], 3),
        "right_x": round(right["x"], 3),
        "right_y": round(right["y"], 3),
        "left_w": round(left["w"], 3),
        "left_h": round(left["h"], 3),
        "right_w": round(right["w"], 3),
        "right_h": round(right["h"], 3),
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


def select_rows(rows: list[dict[str, object]], mode: str, frame_start: int, frame_end: int) -> list[dict[str, object]]:
    if mode == "all":
        return rows
    if mode == "range":
        selected = [row for row in rows if frame_start <= int(row["frame_id"]) <= frame_end]
        if selected:
            return selected
    return max(consecutive_runs(rows), key=len)


def fit_selected_rows(
    rows: list[dict[str, object]],
    args: argparse.Namespace,
    calib: dict[str, np.ndarray],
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
    left_model: Path,
    right_model: Path,
    calibration_path: Path,
    fps: float,
    left_info: dict[str, Any],
    right_info: dict[str, Any],
    processed: int,
    left_only: int,
    right_only: int,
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
    frame_offset_summary: dict[str, object],
) -> dict[str, Any]:
    repo_root = Path.cwd().resolve()
    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "fps": fps,
        "processed_frames": processed,
        "valid_triangulated_frames": len(all_rows),
        "selected_frames": len(rows),
        "left_only_detections": left_only,
        "right_only_detections": right_only,
        "match_rate": round(len(all_rows) / max(processed, 1), 4),
        "frame_offset": frame_offset_summary,
        "fit_mode": fit_summary.get("fit_mode"),
        "requested_fit_mode": args.fit_mode,
        "gravity_mps2": args.gravity_mps2,
        "bounce_frame": fit_summary.get("bounce_frame"),
        "bounce_timestamp": fit_summary.get("bounce_timestamp"),
        "bounce_position_camera_m": fit_summary.get("bounce_position_camera_m"),
        "preprocess": fit_summary.get("preprocess"),
    }
    return {
        "version": 1,
        "summary": summary,
        "videos": {
            "left": {"path": relpath(left_video, repo_root), **left_info},
            "right": {"path": relpath(right_video, repo_root), **right_info},
        },
        "inputs": {
            "left_model": relpath(left_model, repo_root),
            "right_model": relpath(right_model, repo_root),
            "calibration": relpath(calibration_path, repo_root),
            "confidence": args.confidence,
            "class_id": args.class_id,
            "imgsz": args.imgsz,
            "frame_start": args.frame_start,
            "frame_end": args.frame_end,
            "stride": args.stride,
            "right_frame_offset": args.right_frame_offset,
            "auto_frame_offset_search_radius": args.auto_frame_offset_search_radius,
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


def report_frame(row: dict[str, object]) -> dict[str, Any]:
    right_frame_id = int(row.get("right_frame_id") or row["frame_id"])
    return {
        "frameId": int(row["frame_id"]),
        "rightFrameId": right_frame_id,
        "timestamp": float(row["timestamp"]),
        "left": {
            "x": float(row["left_x"]),
            "y": float(row["left_y"]),
            "w": float(row["left_w"]),
            "h": float(row["left_h"]),
        },
        "right": {
            "x": float(row["right_x"]),
            "y": float(row["right_y"]),
            "w": float(row["right_w"]),
            "h": float(row["right_h"]),
        },
        "point": {"x": float(row["x3d"]), "y": float(row["y3d"]), "z": float(row["z3d"])},
        "velocity": {
            "x": blankable_float(row.get("vx3d")),
            "y": blankable_float(row.get("vy3d")),
            "z": blankable_float(row.get("vz3d")),
            "speed": blankable_float(row.get("speed_mps")),
        },
        "epipolarErrorPx": float(row["epipolar_error_px"]),
        "reprojectionErrorPx": float(row["reprojection_error_px"]),
        "confidence": float(row["confidence"]),
    }


def report_fit(row: dict[str, object]) -> dict[str, Any]:
    return {
        "segmentId": str(row.get("segment_id") or "fit"),
        "segmentLabel": str(row.get("segment_label") or "fit"),
        "timestamp": float(row["timestamp"]),
        "dt": float(row["dt"]),
        "point": {"x": float(row["x_fit"]), "y": float(row["y_fit"]), "z": float(row["z_fit"])},
        "velocity": {
            "x": float(row["vx_fit"]),
            "y": float(row["vy_fit"]),
            "z": float(row["vz_fit"]),
            "speed": float(row["speed_fit_mps"]),
        },
    }


def blankable_float(value: object) -> float | None:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def relpath(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def estimated_steps(frame_start: int, frame_end: int, stride: int) -> int:
    return max(0, ((frame_end - frame_start) // max(1, stride)) + 1)


def emit_progress(stage: str, processed: int, total: int, matched: int, message: str) -> None:
    payload = {
        "stage": stage,
        "processed": int(processed),
        "total": int(total),
        "matched": int(matched),
        "message": message,
    }
    print(f"PROGRESS_JSON {json.dumps(payload, ensure_ascii=True)}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
