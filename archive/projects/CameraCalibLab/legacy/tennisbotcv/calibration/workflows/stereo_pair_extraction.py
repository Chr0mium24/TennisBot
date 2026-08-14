from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import cv2


def extract_stereo_pairs(args: argparse.Namespace) -> dict[str, Any]:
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
    pairs: list[dict[str, Any]] = []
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
                pairs.append(
                    {
                        "pair_index": saved,
                        "frame_id": frame_id,
                        "left": str(left_path),
                        "right": str(right_path),
                    }
                )
                print(f"saved pair={saved} frame_id={frame_id} left={left_path} right={right_path}")
                saved += 1

            frame_id += 1
    finally:
        left_cap.release()
        right_cap.release()

    return {
        "status": "ready",
        "saved_pairs": saved,
        "scanned_frames": frame_id,
        "output_dir": str(output_dir),
        "left_video": args.left_video,
        "right_video": args.right_video,
        "every_n": args.every_n,
        "max_pairs": args.max_pairs,
        "prefix": args.prefix,
        "pairs": pairs,
    }
