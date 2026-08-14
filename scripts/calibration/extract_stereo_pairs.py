#!/usr/bin/env python3

from __future__ import annotations

import argparse
from pathlib import Path
import sys

import cv2


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract paired stereo frames for calibration or inspection")
    parser.add_argument("--left-video", required=True)
    parser.add_argument("--right-video", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--every-n", type=int, default=15, help="Keep every Nth synchronized frame pair")
    parser.add_argument("--max-pairs", type=int, default=40)
    parser.add_argument("--prefix", default="pair")
    args = parser.parse_args()

    if args.every_n < 1:
        raise ValueError("--every-n must be >= 1")
    if args.max_pairs < 1:
        raise ValueError("--max-pairs must be >= 1")

    output_dir = Path(args.output_dir)
    left_out = output_dir / "left"
    right_out = output_dir / "right"
    left_out.mkdir(parents=True, exist_ok=True)
    right_out.mkdir(parents=True, exist_ok=True)

    left_cap = cv2.VideoCapture(args.left_video)
    right_cap = cv2.VideoCapture(args.right_video)
    if not left_cap.isOpened():
        raise ValueError(f"Cannot open left video: {args.left_video}")
    if not right_cap.isOpened():
        raise ValueError(f"Cannot open right video: {args.right_video}")

    saved = 0
    frame_id = 0
    try:
        while saved < args.max_pairs:
            left_ok, left_frame = left_cap.read()
            right_ok, right_frame = right_cap.read()
            if not left_ok or not right_ok:
                break

            if frame_id % args.every_n == 0:
                name = f"{args.prefix}_{saved:03d}.jpg"
                left_path = left_out / name
                right_path = right_out / name
                if not cv2.imwrite(str(left_path), left_frame):
                    raise RuntimeError(f"Failed to write {left_path}")
                if not cv2.imwrite(str(right_path), right_frame):
                    raise RuntimeError(f"Failed to write {right_path}")
                print(f"saved pair={saved} frame_id={frame_id} left={left_path} right={right_path}")
                saved += 1

            frame_id += 1
    finally:
        left_cap.release()
        right_cap.release()

    print(f"done saved_pairs={saved} scanned_frames={frame_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
