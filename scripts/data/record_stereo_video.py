#!/usr/bin/env python3

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import cv2


def main() -> int:
    parser = argparse.ArgumentParser(description="Record stereo video from two V4L2 devices")
    parser.add_argument("--left-device", default="/dev/video0")
    parser.add_argument("--right-device", default="/dev/video1")
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--duration", type=float, default=10.0)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    left_path = output_dir / "left.mp4"
    right_path = output_dir / "right.mp4"

    left_cap = _open_capture(args.left_device, args.width, args.height, args.fps)
    right_cap = _open_capture(args.right_device, args.width, args.height, args.fps)
    writer_left = cv2.VideoWriter(str(left_path), cv2.VideoWriter_fourcc(*"mp4v"), args.fps, (args.width, args.height))
    writer_right = cv2.VideoWriter(str(right_path), cv2.VideoWriter_fourcc(*"mp4v"), args.fps, (args.width, args.height))

    start = time.perf_counter()
    left_frames = 0
    right_frames = 0
    dropped_left = 0
    dropped_right = 0
    try:
        while time.perf_counter() - start < args.duration:
            left_ok, left_frame = left_cap.read()
            right_ok, right_frame = right_cap.read()
            if left_ok:
                writer_left.write(left_frame)
                left_frames += 1
            else:
                dropped_left += 1
            if right_ok:
                writer_right.write(right_frame)
                right_frames += 1
            else:
                dropped_right += 1

            if (left_frames + right_frames) % max(int(args.fps), 1) == 0:
                print(
                    f"elapsed={time.perf_counter() - start:.2f}s left_frames={left_frames} right_frames={right_frames} dropped_left={dropped_left} dropped_right={dropped_right}",
                    flush=True,
                )
    finally:
        left_cap.release()
        right_cap.release()
        writer_left.release()
        writer_right.release()

    meta = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "left_device": args.left_device,
        "right_device": args.right_device,
        "fps": args.fps,
        "width": args.width,
        "height": args.height,
        "duration_s": args.duration,
        "left_frames": left_frames,
        "right_frames": right_frames,
        "dropped_left": dropped_left,
        "dropped_right": dropped_right,
    }
    (output_dir / "session_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Saved left={left_path} right={right_path} meta={output_dir / 'session_meta.json'}")
    return 0


def _open_capture(device: str, width: int, height: int, fps: float) -> cv2.VideoCapture:
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open camera device: {device}")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_FPS, fps)
    return cap


if __name__ == "__main__":
    raise SystemExit(main())
