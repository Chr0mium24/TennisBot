#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path
import sys

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from tennisbotcv_minimal.detectors import BallDetector, DetectorSpec, MotionHsvBallDetector, build_detector
from tennisbotcv_minimal.tracker import SimpleBallTracker
from tennisbotcv_minimal.types import FrameSample


DEFAULT_CAM1 = "data/samples/record/session_20260515_094552_cam1.mp4"
DEFAULT_CAM2 = "data/samples/record/session_20260515_094552_cam2.mp4"
DEFAULT_OUTPUT = "logs/runs/real_ball_detection_overlay.mp4"


def main() -> int:
    parser = argparse.ArgumentParser(description="Overlay real motion_hsv ball detections on recorded camera videos.")
    parser.add_argument("--cam1", default=DEFAULT_CAM1)
    parser.add_argument("--cam2", default=DEFAULT_CAM2)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--max-frames", type=int, default=145)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--display-width", type=int, default=1920)
    parser.add_argument("--display-height", type=int, default=1080)
    parser.add_argument("--detector", choices=["motion_hsv", "yolo"], default="motion_hsv")
    parser.add_argument("--yolo-model", default="yolov8n.pt")
    parser.add_argument("--yolo-imgsz", type=int, default=1280)
    parser.add_argument("--confidence", type=float, default=None)
    args = parser.parse_args()

    cap1 = cv2.VideoCapture(args.cam1)
    cap2 = cv2.VideoCapture(args.cam2)
    if not cap1.isOpened():
        raise RuntimeError(f"Cannot open cam1 video: {args.cam1}")
    if not cap2.isOpened():
        raise RuntimeError(f"Cannot open cam2 video: {args.cam2}")

    fps = args.fps or cap1.get(cv2.CAP_PROP_FPS) or 30.0
    frame_count = int(min(
        args.max_frames,
        cap1.get(cv2.CAP_PROP_FRAME_COUNT) or args.max_frames,
        cap2.get(cv2.CAP_PROP_FRAME_COUNT) or args.max_frames,
    ))

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(output_path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (args.display_width, args.display_height),
    )
    if not writer.isOpened():
        raise RuntimeError(f"Cannot open output writer: {output_path}")

    detectors = {
        "cam1": _build_detector(args.detector, args),
        "cam2": _build_detector(args.detector, args),
    }
    trackers = {
        "cam1": SimpleBallTracker(max_match_distance_px=180),
        "cam2": SimpleBallTracker(max_match_distance_px=180),
    }
    trails: dict[str, list[tuple[int, int]]] = {"cam1": [], "cam2": []}
    selected_counts = {"cam1": 0, "cam2": 0}

    try:
        for frame_id in range(frame_count):
            ok1, frame1 = cap1.read()
            ok2, frame2 = cap2.read()
            if not ok1 or not ok2:
                break

            timestamp = frame_id / fps
            frame1 = _process_frame(frame1, "cam1", frame_id, timestamp, detectors, trackers, trails, selected_counts)
            frame2 = _process_frame(frame2, "cam2", frame_id, timestamp, detectors, trackers, trails, selected_counts)

            top = _fit_to_box(frame1, args.display_width // 2, args.display_height)
            bottom = _fit_to_box(frame2, args.display_width // 2, args.display_height)
            canvas = np.full((args.display_height, args.display_width, 3), (18, 20, 26), dtype=np.uint8)
            canvas[:, :args.display_width // 2] = top
            canvas[:, args.display_width // 2:] = bottom
            cv2.line(canvas, (args.display_width // 2, 0), (args.display_width // 2, args.display_height), (70, 76, 88), 2)
            writer.write(canvas)
    finally:
        cap1.release()
        cap2.release()
        writer.release()

    print(f"saved overlay={output_path}")
    print(f"selected_frames cam1={selected_counts['cam1']} cam2={selected_counts['cam2']}")
    return 0


def _build_detector(kind: str, args: argparse.Namespace) -> BallDetector:
    if kind == "yolo":
        return build_detector(DetectorSpec(
            kind="yolo",
            confidence_threshold=0.05 if args.confidence is None else args.confidence,
            yolo_model_path=args.yolo_model,
            yolo_class_names=("sports ball",),
            yolo_imgsz=args.yolo_imgsz,
        ))

    return MotionHsvBallDetector(
        confidence_threshold=0.16 if args.confidence is None else args.confidence,
        hue_min=18,
        hue_max=62,
        saturation_min=25,
        value_min=95,
        motion_threshold=8,
        motion_blur_kernel=3,
        min_area_px=2,
        max_area_px=360,
        min_box_size_px=2,
        max_box_size_px=48,
        max_aspect_ratio=3.5,
        roi_padding_px=18,
        temporal_max_distance_px=220,
        temporal_score_weight=0.30,
        roi_x_min=None,
        roi_y_min=None,
        roi_x_max=None,
        roi_y_max=None,
    )


def _process_frame(
    frame: np.ndarray,
    cam_name: str,
    frame_id: int,
    timestamp: float,
    detectors: dict[str, BallDetector],
    trackers: dict[str, SimpleBallTracker],
    trails: dict[str, list[tuple[int, int]]],
    selected_counts: dict[str, int],
) -> np.ndarray:
    sample = FrameSample(
        frame_id=frame_id,
        timestamp=timestamp,
        ball_x=None,
        ball_y=None,
        pixels=frame,
    )
    detections = detectors[cam_name].detect_all(sample)
    track = trackers[cam_name].update(detections)

    overlay = frame.copy()
    for det in detections[:8]:
        x0 = int(det.bbox_x)
        y0 = int(det.bbox_y)
        x1 = int(det.bbox_x + det.bbox_w)
        y1 = int(det.bbox_y + det.bbox_h)
        cv2.rectangle(overlay, (x0, y0), (x1, y1), (0, 130, 255), 2, cv2.LINE_AA)
        cv2.circle(overlay, (int(det.x), int(det.y)), 7, (0, 180, 255), 2, cv2.LINE_AA)

    if track is not None and track.confidence > 0.0:
        selected_counts[cam_name] += 1
        point = (int(track.x), int(track.y))
        trails[cam_name].append(point)
        trails[cam_name] = trails[cam_name][-45:]
        for i in range(1, len(trails[cam_name])):
            cv2.line(overlay, trails[cam_name][i - 1], trails[cam_name][i], (0, 255, 255), 3, cv2.LINE_AA)
        cv2.circle(overlay, point, 20, (0, 255, 255), 3, cv2.LINE_AA)
        cv2.drawMarker(overlay, point, (0, 255, 255), cv2.MARKER_CROSS, 34, 3, cv2.LINE_AA)
        cv2.putText(
            overlay,
            f"selected real detection conf={track.confidence:.2f} lost={track.lost_count}",
            (point[0] + 28, max(36, point[1] - 18)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 255),
            2,
            cv2.LINE_AA,
        )

    header = f"{cam_name.upper()}  REAL motion_hsv detections={len(detections)}  frame={frame_id}"
    cv2.rectangle(overlay, (0, 0), (overlay.shape[1], 62), (0, 0, 0), -1)
    cv2.putText(overlay, header, (24, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (240, 245, 250), 2, cv2.LINE_AA)
    return overlay


def _fit_to_box(frame: np.ndarray, width: int, height: int) -> np.ndarray:
    src_h, src_w = frame.shape[:2]
    scale = min(width / src_w, height / src_h)
    new_w = max(1, int(src_w * scale))
    new_h = max(1, int(src_h * scale))
    resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)
    canvas = np.full((height, width, 3), (18, 20, 26), dtype=np.uint8)
    x0 = (width - new_w) // 2
    y0 = (height - new_h) // 2
    canvas[y0:y0 + new_h, x0:x0 + new_w] = resized
    return canvas


if __name__ == "__main__":
    raise SystemExit(main())
