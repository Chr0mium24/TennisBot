#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np


DEFAULT_CAM1 = "data/samples/record/session_20260515_094552_cam1.mp4"
DEFAULT_CAM2 = "data/samples/record/session_20260515_094552_cam2.mp4"
DEFAULT_OUTPUT = "logs/runs/spatial_demo_overlay.mp4"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a simulated stereo spatial demo overlay video.")
    parser.add_argument("--cam1", default=DEFAULT_CAM1)
    parser.add_argument("--cam2", default=DEFAULT_CAM2)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--max-frames", type=int, default=145)
    parser.add_argument("--fps", type=float, default=30.0)
    args = parser.parse_args()

    cam1_path = Path(args.cam1)
    cam2_path = Path(args.cam2)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cap1 = cv2.VideoCapture(str(cam1_path))
    cap2 = cv2.VideoCapture(str(cam2_path))
    if not cap1.isOpened():
        raise RuntimeError(f"Cannot open cam1 video: {cam1_path}")
    if not cap2.isOpened():
        raise RuntimeError(f"Cannot open cam2 video: {cam2_path}")

    fps = args.fps or cap1.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(min(
        args.max_frames,
        cap1.get(cv2.CAP_PROP_FRAME_COUNT) or args.max_frames,
        cap2.get(cv2.CAP_PROP_FRAME_COUNT) or args.max_frames,
    ))
    if total <= 0:
        total = args.max_frames

    writer = cv2.VideoWriter(
        str(output_path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (1920, 1080),
    )
    if not writer.isOpened():
        raise RuntimeError(f"Cannot open output video writer: {output_path}")

    left_trail: list[tuple[int, int]] = []
    right_trail: list[tuple[int, int]] = []

    try:
        for frame_id in range(total):
            ok1, frame1 = cap1.read()
            ok2, frame2 = cap2.read()
            if not ok1 or not ok2:
                break

            canvas = np.full((1080, 1920, 3), (22, 25, 31), dtype=np.uint8)
            view1 = cv2.resize(frame1, (960, 540), interpolation=cv2.INTER_AREA)
            view2 = cv2.resize(frame2, (960, 540), interpolation=cv2.INTER_AREA)
            canvas[:540, :960] = view1
            canvas[:540, 960:] = view2

            progress = frame_id / max(total - 1, 1)
            left_pt = _simulated_image_point(progress, 960, 540, offset=-0.04)
            right_pt = _simulated_image_point(progress, 960, 540, offset=0.07)
            left_trail.append(left_pt)
            right_trail.append(right_pt)
            left_trail = left_trail[-28:]
            right_trail = right_trail[-28:]

            world = _simulated_world_state(progress)
            landing = (5.9, 18.4)
            time_to_landing = max(0.0, 1.42 - progress * 1.15)
            confidence = min(0.94, 0.72 + progress * 0.2)

            _draw_camera_overlay(canvas, "CAM 1 WIDE", left_pt, left_trail, x_offset=0)
            _draw_camera_overlay(canvas, "CAM 2 TELE", (right_pt[0] + 960, right_pt[1]), [(x + 960, y) for x, y in right_trail], x_offset=960)
            _draw_dashboard(canvas, frame_id, fps, progress, world, landing, time_to_landing, confidence)

            writer.write(canvas)
    finally:
        cap1.release()
        cap2.release()
        writer.release()

    print(f"saved demo={output_path}")
    return 0


def _simulated_image_point(progress: float, width: int, height: int, offset: float) -> tuple[int, int]:
    x = width * (0.22 + 0.58 * progress + offset)
    arc = 4.0 * (progress - 0.52) ** 2
    y = height * (0.72 - 0.44 * (1.0 - arc))
    return int(np.clip(x, 40, width - 40)), int(np.clip(y, 48, height - 36))


def _simulated_world_state(progress: float) -> tuple[float, float, float]:
    x = 4.2 + 2.1 * progress
    y = 5.8 + 12.6 * progress
    z = max(0.18, 2.8 - 4.0 * (progress - 0.42) ** 2)
    return x, y, z


def _draw_camera_overlay(
    canvas: np.ndarray,
    label: str,
    point: tuple[int, int],
    trail: list[tuple[int, int]],
    x_offset: int,
) -> None:
    cv2.rectangle(canvas, (x_offset, 0), (x_offset + 959, 539), (0, 0, 0), 2)
    _label(canvas, label, (x_offset + 20, 34), scale=0.8, color=(255, 255, 255))
    _label(canvas, "SIMULATED DETECTION", (x_offset + 20, 70), scale=0.58, color=(0, 220, 255))

    for i in range(1, len(trail)):
        alpha = i / max(len(trail) - 1, 1)
        color = (0, int(140 + 100 * alpha), 255)
        cv2.line(canvas, trail[i - 1], trail[i], color, 2, cv2.LINE_AA)

    x, y = point
    cv2.circle(canvas, (x, y), 18, (0, 220, 255), 2, cv2.LINE_AA)
    cv2.circle(canvas, (x, y), 5, (0, 255, 255), -1, cv2.LINE_AA)
    cv2.rectangle(canvas, (x - 22, y - 22), (x + 22, y + 22), (0, 220, 255), 2, cv2.LINE_AA)
    _label(canvas, "ball", (x + 28, y - 18), scale=0.55, color=(0, 255, 255))


def _draw_dashboard(
    canvas: np.ndarray,
    frame_id: int,
    fps: float,
    progress: float,
    world: tuple[float, float, float],
    landing: tuple[float, float],
    time_to_landing: float,
    confidence: float,
) -> None:
    cv2.rectangle(canvas, (0, 540), (1920, 1080), (22, 25, 31), -1)
    cv2.line(canvas, (0, 540), (1920, 540), (70, 76, 88), 2)
    _label(canvas, "SIMULATED STEREO SPATIAL RESULT", (40, 600), scale=1.05, color=(0, 220, 255), thickness=2)
    _label(canvas, "Demonstration overlay only - not a calibrated measurement", (40, 640), scale=0.66, color=(190, 196, 208))

    x, y, z = world
    rows = [
        ("Frame", f"{frame_id:04d}  ({frame_id / max(fps, 1e-6):.2f}s)"),
        ("3D ball position", f"X={x:.2f} m   Y={y:.2f} m   Z={z:.2f} m"),
        ("Predicted landing", f"X={landing[0]:.2f} m   Y={landing[1]:.2f} m"),
        ("Time to landing", f"{time_to_landing:.2f} s"),
        ("Confidence", f"{confidence:.2f}"),
    ]
    y0 = 700
    for index, (key, value) in enumerate(rows):
        yy = y0 + index * 54
        _label(canvas, key, (52, yy), scale=0.62, color=(150, 160, 175))
        _label(canvas, value, (310, yy), scale=0.74, color=(245, 248, 252), thickness=2)

    _draw_3d_scene(canvas, origin=(1000, 600), size=(840, 420), progress=progress, ball=world, landing=landing)


def _draw_court_map(
    canvas: np.ndarray,
    origin: tuple[int, int],
    size: tuple[int, int],
    ball: tuple[float, float],
    landing: tuple[float, float],
) -> None:
    ox, oy = origin
    w, h = size
    cv2.rectangle(canvas, (ox - 18, oy - 18), (ox + w + 18, oy + h + 18), (35, 43, 54), -1)
    cv2.rectangle(canvas, (ox, oy), (ox + w, oy + h), (50, 122, 83), -1)
    cv2.rectangle(canvas, (ox, oy), (ox + w, oy + h), (230, 235, 230), 2)
    cv2.line(canvas, (ox, oy + h // 2), (ox + w, oy + h // 2), (230, 235, 230), 2)
    cv2.line(canvas, (ox + w // 2, oy + int(h * 0.23)), (ox + w // 2, oy + int(h * 0.77)), (230, 235, 230), 1)
    cv2.line(canvas, (ox + int(w * 0.15), oy), (ox + int(w * 0.15), oy + h), (230, 235, 230), 1)
    cv2.line(canvas, (ox + int(w * 0.85), oy), (ox + int(w * 0.85), oy + h), (230, 235, 230), 1)
    cv2.line(canvas, (ox + int(w * 0.15), oy + int(h * 0.23)), (ox + int(w * 0.85), oy + int(h * 0.23)), (230, 235, 230), 1)
    cv2.line(canvas, (ox + int(w * 0.15), oy + int(h * 0.77)), (ox + int(w * 0.85), oy + int(h * 0.77)), (230, 235, 230), 1)

    def map_pt(pt: tuple[float, float]) -> tuple[int, int]:
        px = ox + int(np.clip(pt[0] / 10.97, 0, 1) * w)
        py = oy + h - int(np.clip(pt[1] / 23.77, 0, 1) * h)
        return px, py

    ball_px = map_pt(ball)
    landing_px = map_pt(landing)
    cv2.circle(canvas, ball_px, 8, (0, 255, 255), -1, cv2.LINE_AA)
    cv2.drawMarker(canvas, landing_px, (0, 100, 255), cv2.MARKER_TILTED_CROSS, 26, 3, cv2.LINE_AA)
    cv2.line(canvas, ball_px, landing_px, (0, 190, 255), 2, cv2.LINE_AA)
    _label(canvas, "court map", (ox, oy - 28), scale=0.62, color=(245, 248, 252))
    _label(canvas, "landing", (landing_px[0] + 12, landing_px[1]), scale=0.48, color=(0, 180, 255))


def _draw_3d_scene(
    canvas: np.ndarray,
    origin: tuple[int, int],
    size: tuple[int, int],
    progress: float,
    ball: tuple[float, float, float],
    landing: tuple[float, float],
) -> None:
    ox, oy = origin
    w, h = size
    cv2.rectangle(canvas, (ox - 24, oy - 24), (ox + w + 24, oy + h + 24), (35, 43, 54), -1)
    _label(canvas, "3D spatial simulation", (ox, oy - 34), scale=0.72, color=(245, 248, 252), thickness=2)

    def project(pt: tuple[float, float, float]) -> tuple[int, int]:
        x, y, z = pt
        sx = ox + int(w * 0.5 + (x - 5.485) * 26 + (y - 11.885) * 11)
        sy = oy + int(h * 0.78 - (y - 11.885) * 9 - z * 42)
        return sx, sy

    court = [
        (0.0, 0.0, 0.0),
        (10.97, 0.0, 0.0),
        (10.97, 23.77, 0.0),
        (0.0, 23.77, 0.0),
    ]
    court_pts = np.array([project(p) for p in court], dtype=np.int32)
    cv2.fillPoly(canvas, [court_pts], (45, 108, 78))
    cv2.polylines(canvas, [court_pts], True, (230, 235, 230), 2, cv2.LINE_AA)

    lines = [
        ((0.0, 11.885, 0.0), (10.97, 11.885, 0.0)),
        ((1.37, 0.0, 0.0), (1.37, 23.77, 0.0)),
        ((9.60, 0.0, 0.0), (9.60, 23.77, 0.0)),
        ((1.37, 5.485, 0.0), (9.60, 5.485, 0.0)),
        ((1.37, 18.285, 0.0), (9.60, 18.285, 0.0)),
        ((5.485, 5.485, 0.0), (5.485, 18.285, 0.0)),
    ]
    for a, b in lines:
        cv2.line(canvas, project(a), project(b), (220, 226, 220), 1, cv2.LINE_AA)

    cam1 = (-1.2, -3.2, 2.2)
    cam2 = (12.0, -2.6, 2.6)
    for name, cam, color in (("cam1 wide", cam1, (0, 220, 255)), ("cam2 tele", cam2, (255, 180, 0))):
        cp = project(cam)
        bp = project(ball)
        cv2.circle(canvas, cp, 8, color, -1, cv2.LINE_AA)
        cv2.line(canvas, cp, bp, color, 1, cv2.LINE_AA)
        _draw_camera_icon(canvas, cp, color)
        _label(canvas, name, (cp[0] + 12, cp[1] - 10), scale=0.46, color=color)

    trajectory = []
    for i in range(26):
        t = min(1.0, progress + i * 0.018)
        x = 4.2 + 2.1 * t
        y = 5.8 + 12.6 * t
        z = max(0.05, 2.8 - 4.0 * (t - 0.42) ** 2)
        trajectory.append(project((x, y, z)))
    for i in range(1, len(trajectory)):
        cv2.line(canvas, trajectory[i - 1], trajectory[i], (0, 210, 255), 2, cv2.LINE_AA)
        if i % 5 == 0:
            cv2.circle(canvas, trajectory[i], 3, (0, 255, 255), -1, cv2.LINE_AA)

    ball_px = project(ball)
    landing_px = project((landing[0], landing[1], 0.0))
    cv2.circle(canvas, ball_px, 10, (0, 255, 255), -1, cv2.LINE_AA)
    cv2.circle(canvas, ball_px, 18, (0, 255, 255), 1, cv2.LINE_AA)
    cv2.drawMarker(canvas, landing_px, (0, 100, 255), cv2.MARKER_TILTED_CROSS, 28, 3, cv2.LINE_AA)
    cv2.line(canvas, ball_px, landing_px, (0, 190, 255), 1, cv2.LINE_AA)

    _label(canvas, "predicted trajectory", (ox + 560, oy + 42), scale=0.52, color=(0, 220, 255))
    _label(canvas, "landing point", (landing_px[0] + 14, landing_px[1] + 4), scale=0.46, color=(0, 150, 255))
    _draw_signal_panel(canvas, origin=(ox + 560, oy + 86), confidence=0.72 + progress * 0.2)


def _draw_camera_icon(canvas: np.ndarray, center: tuple[int, int], color: tuple[int, int, int]) -> None:
    x, y = center
    pts = np.array([(x - 14, y - 8), (x + 10, y - 8), (x + 18, y), (x + 10, y + 8), (x - 14, y + 8)], dtype=np.int32)
    cv2.polylines(canvas, [pts], True, color, 2, cv2.LINE_AA)


def _draw_signal_panel(canvas: np.ndarray, origin: tuple[int, int], confidence: float) -> None:
    ox, oy = origin
    _label(canvas, "Stereo pipeline", (ox, oy), scale=0.58, color=(245, 248, 252), thickness=2)
    items = [
        ("cam sync", 0.96),
        ("left detect", 0.91),
        ("right detect", 0.88),
        ("triangulate", 0.84),
        ("landing pred", confidence),
    ]
    for i, (name, value) in enumerate(items):
        y = oy + 38 + i * 36
        _label(canvas, name, (ox, y), scale=0.46, color=(165, 174, 188))
        cv2.rectangle(canvas, (ox + 128, y - 12), (ox + 268, y + 4), (55, 62, 74), -1)
        cv2.rectangle(canvas, (ox + 128, y - 12), (ox + 128 + int(140 * value), y + 4), (0, 180, 255), -1)
        _label(canvas, f"{value:.2f}", (ox + 284, y + 1), scale=0.42, color=(230, 236, 245))


def _label(
    image: np.ndarray,
    text: str,
    pos: tuple[int, int],
    scale: float = 0.6,
    color: tuple[int, int, int] = (255, 255, 255),
    thickness: int = 1,
) -> None:
    cv2.putText(image, text, pos, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thickness + 3, cv2.LINE_AA)
    cv2.putText(image, text, pos, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thickness, cv2.LINE_AA)


if __name__ == "__main__":
    raise SystemExit(main())
