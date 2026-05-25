#!/usr/bin/env python3
"""Extract every frame from cam1/cam2 recordings into a YOLO image tree."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import cv2


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}


def parse_args() -> argparse.Namespace:
    yolo_root = Path(__file__).resolve().parents[1]
    repo_root = yolo_root.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=repo_root / "data" / "raw" / "stereo_sessions" / "mp4",
        help="Directory containing mp4 files named with _cam1/_cam2.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=yolo_root / "dataset" / "images",
        help="Output image root. Camera subdirectories are created below it.",
    )
    parser.add_argument(
        "--labels",
        type=Path,
        default=yolo_root / "dataset" / "labels",
        help="YOLO label root. Camera subdirectories are created below it.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=yolo_root / "dataset" / "frame_manifest.csv",
        help="CSV manifest mapping output images back to source videos.",
    )
    parser.add_argument(
        "--frame-step",
        type=int,
        default=1,
        help="Keep every Nth frame. Default 1 keeps every frame.",
    )
    parser.add_argument(
        "--jpeg-quality",
        type=int,
        default=95,
        help="JPEG quality from 1 to 100.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Rewrite image files that already exist.",
    )
    return parser.parse_args()


def camera_name(path: Path) -> str | None:
    stem = path.stem.lower()
    if stem.endswith("_cam1") or "_cam1_" in stem:
        return "cam1"
    if stem.endswith("_cam2") or "_cam2_" in stem:
        return "cam2"
    return None


def iter_videos(input_dir: Path) -> list[Path]:
    return sorted(input_dir.glob("*.mp4"))


def image_name(video: Path, frame_index: int) -> str:
    return f"{video.stem}_frame_{frame_index:06d}.jpg"


def extract_video(
    video: Path,
    image_root: Path,
    frame_step: int,
    jpeg_quality: int,
    overwrite: bool,
) -> list[tuple[str, str, int]]:
    cam = camera_name(video)
    if cam is None:
        print(f"skip {video}: filename does not contain cam1/cam2")
        return []

    out_dir = image_root / cam
    out_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f"could not open video: {video}")

    rows: list[tuple[str, str, int]] = []
    frame_index = 0
    written = 0
    params = [int(cv2.IMWRITE_JPEG_QUALITY), max(1, min(100, jpeg_quality))]

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if frame_index % frame_step != 0:
            frame_index += 1
            continue

        out_path = out_dir / image_name(video, frame_index)
        if overwrite or not out_path.exists():
            if not cv2.imwrite(str(out_path), frame, params):
                raise RuntimeError(f"could not write image: {out_path}")
            written += 1
        rows.append((str(out_path), str(video), frame_index))
        frame_index += 1

    cap.release()
    print(f"{video.name}: {len(rows)} frames, {written} written -> {out_dir}")
    return rows


def main() -> int:
    args = parse_args()
    if args.frame_step < 1:
        raise ValueError("--frame-step must be >= 1")
    if not args.input.exists():
        raise FileNotFoundError(args.input)

    args.output.mkdir(parents=True, exist_ok=True)
    for cam in ("cam1", "cam2"):
        (args.output / cam).mkdir(parents=True, exist_ok=True)
        (args.labels / cam).mkdir(parents=True, exist_ok=True)

    rows: list[tuple[str, str, int]] = []
    for video in iter_videos(args.input):
        rows.extend(
            extract_video(
                video=video,
                image_root=args.output,
                frame_step=args.frame_step,
                jpeg_quality=args.jpeg_quality,
                overwrite=args.overwrite,
            )
        )

    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    with args.manifest.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["image_path", "source_video", "source_frame"])
        writer.writerows(rows)

    print(f"manifest: {args.manifest}")
    print(f"total frames indexed: {len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
