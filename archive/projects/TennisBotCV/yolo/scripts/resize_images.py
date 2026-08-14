#!/usr/bin/env python3
"""Resize YOLO images in place while keeping normalized labels valid."""

from __future__ import annotations

import argparse
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import cv2


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def parse_args() -> argparse.Namespace:
    yolo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, default=yolo_root / "dataset" / "images")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--jpeg-quality", type=int, default=92)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def iter_images(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


def resize_one(path: Path, width: int, height: int, jpeg_quality: int, dry_run: bool) -> str:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise RuntimeError(f"could not read image: {path}")

    old_h, old_w = image.shape[:2]
    if (old_w, old_h) == (width, height):
        return "skipped"

    if dry_run:
        return "would_resize"

    resized = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
    temp_path = path.with_name(f".{path.name}.tmp{path.suffix}")
    params: list[int] = []
    if path.suffix.lower() in {".jpg", ".jpeg"}:
        params = [int(cv2.IMWRITE_JPEG_QUALITY), max(1, min(100, jpeg_quality))]
    if not cv2.imwrite(str(temp_path), resized, params):
        raise RuntimeError(f"could not write image: {temp_path}")
    temp_path.replace(path)
    return "resized"


def main() -> int:
    args = parse_args()
    if not args.images.exists():
        raise FileNotFoundError(args.images)

    cv2.setNumThreads(1)
    images = iter_images(args.images)
    print(f"images: {len(images)}")
    print(f"target: {args.width}x{args.height}")
    print(f"workers: {args.workers}")
    if args.dry_run:
        print("dry run: no files will be changed")

    counts = {"resized": 0, "skipped": 0, "would_resize": 0}
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                resize_one,
                path,
                args.width,
                args.height,
                args.jpeg_quality,
                args.dry_run,
            ): path
            for path in images
        }
        for done, future in enumerate(as_completed(futures), start=1):
            status = future.result()
            counts[status] = counts.get(status, 0) + 1
            if done % 250 == 0 or done == len(images):
                print(
                    f"processed {done}/{len(images)} "
                    f"resized={counts['resized']} "
                    f"skipped={counts['skipped']} "
                    f"would_resize={counts['would_resize']}"
                )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
