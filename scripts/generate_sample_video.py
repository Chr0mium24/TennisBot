#!/usr/bin/env python3
"""Convert the PPM image sequence in data/samples/image_sequence/ to an MP4 video."""

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"

if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

import cv2

from tennisbotcv_minimal.io_utils import load_ppm_pixels


def _ppm_to_bgr(width: int, height: int, rgb_pixels: list[tuple[int, int, int]]):
    import numpy as np

    bgr = np.zeros((height, width, 3), dtype=np.uint8)
    for idx, (r, g, b) in enumerate(rgb_pixels):
        y = idx // width
        x = idx % width
        bgr[y, x] = (b, g, r)
    return bgr


def main() -> int:
    sequence_dir = REPO_ROOT / "data" / "samples" / "image_sequence"
    metadata_path = sequence_dir / "frames.jsonl"
    if not metadata_path.exists():
        print(f"Missing: {metadata_path}")
        return 1

    lines = metadata_path.read_text(encoding="utf-8").splitlines()
    frame_count = sum(1 for line in lines if line.strip())

    out_path = REPO_ROOT / "data" / "samples" / "sample_video.mp4"
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(out_path), fourcc, 25.0, (64, 36))
    if not writer.isOpened():
        print(f"Failed to create video writer: {out_path}")
        return 1

    written = 0
    for line in lines:
        if not line.strip():
            continue
        import json

        payload = json.loads(line)
        file_name = payload["file_name"]
        ppm_path = sequence_dir / file_name
        if not ppm_path.exists():
            print(f"Missing frame: {ppm_path}")
            continue

        width, height, pixels = load_ppm_pixels(ppm_path)
        bgr = _ppm_to_bgr(width, height, pixels)
        writer.write(bgr)
        written += 1

    writer.release()
    print(f"Video written: {out_path} ({written} frames)")

    actual_frames = 0
    cap = cv2.VideoCapture(str(out_path))
    while cap.read()[0]:
        actual_frames += 1
    cap.release()
    if actual_frames != written:
        print(f"Warning: wrote {written} frames, video reports {actual_frames}")
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
