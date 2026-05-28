#!/usr/bin/env python3
"""Create a brightness/contrast augmented YOLO dataset."""

from __future__ import annotations

import argparse
import math
import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import cv2


IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
SAFE_VARIANT_NAME = re.compile(r"^[A-Za-z0-9_-]+$")


def read_excluded_images(yolo_root: Path) -> set[str]:
    path = yolo_root / "excluded_images.txt"
    if not path.is_file():
        return set()
    excluded: set[str] = set()
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#"):
            excluded.add(line)
    return excluded


def image_rel_path(yolo_root: Path, image_path: Path) -> str:
    return image_path.relative_to(yolo_root / "images").as_posix()


@dataclass(frozen=True)
class Sample:
    image: Path
    label: Path


@dataclass(frozen=True)
class Variant:
    name: str
    alpha: float
    beta: int


@dataclass(frozen=True)
class GeneratedSample:
    original: Path
    augmented: tuple[Path, ...]


def parse_args() -> argparse.Namespace:
    yolo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yolo-root", type=Path, default=yolo_root / "dataset")
    parser.add_argument(
        "--output",
        type=Path,
        default=yolo_root / "runs" / "brightness_contrast_first700",
        help="Output YOLO dataset root. The source dataset is not modified.",
    )
    parser.add_argument("--camera", default="cam1", choices=("cam1", "cam2"))
    parser.add_argument("--limit", type=int, default=700)
    parser.add_argument("--allow-fewer", action="store_true")
    parser.add_argument("--positive-only", action="store_true", help="Skip empty negative labels.")
    parser.add_argument(
        "--variants",
        default="dark:1.0:-30,bright:1.0:30,contrast_low:0.85:0,contrast_high:1.15:0",
        help="Comma-separated name:contrast_alpha:brightness_beta entries.",
    )
    parser.add_argument("--val-ratio", type=float, default=0.1)
    parser.add_argument("--jpeg-quality", type=int, default=92)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def parse_variants(text: str) -> list[Variant]:
    variants: list[Variant] = []
    for item in [part.strip() for part in text.split(",") if part.strip()]:
        parts = item.split(":")
        if len(parts) != 3:
            raise ValueError(f"Variant must be name:alpha:beta, got {item!r}")
        name, alpha_text, beta_text = parts
        if not SAFE_VARIANT_NAME.match(name):
            raise ValueError(f"Variant name must use letters, numbers, '_' or '-': {name!r}")
        alpha = float(alpha_text)
        beta = int(float(beta_text))
        if not math.isfinite(alpha) or alpha <= 0:
            raise ValueError(f"Variant alpha must be positive, got {alpha_text!r}")
        if not -255 <= beta <= 255:
            raise ValueError(f"Variant beta must be in [-255, 255], got {beta_text!r}")
        variants.append(Variant(name=name, alpha=alpha, beta=beta))
    if not variants:
        raise ValueError("At least one variant is required.")
    return variants


def image_for_label(yolo_root: Path, camera: str, label_path: Path) -> Path | None:
    image_dir = yolo_root / "images" / camera
    for suffix in IMAGE_SUFFIXES:
        candidate = image_dir / f"{label_path.stem}{suffix}"
        if candidate.exists():
            return candidate
    return None


def collect_samples(
    yolo_root: Path,
    camera: str,
    limit: int,
    allow_fewer: bool,
    positive_only: bool,
) -> list[Sample]:
    labels_dir = yolo_root / "labels" / camera
    if not labels_dir.exists():
        raise FileNotFoundError(labels_dir)

    samples: list[Sample] = []
    missing_images: list[Path] = []
    skipped_empty = 0
    skipped_excluded = 0
    excluded_images = read_excluded_images(yolo_root)
    for label_path in sorted(labels_dir.glob("*.txt")):
        if positive_only and not label_path.read_text(encoding="utf-8").strip():
            skipped_empty += 1
            continue

        image_path = image_for_label(yolo_root, camera, label_path)
        if image_path is None:
            missing_images.append(label_path)
            continue
        if image_rel_path(yolo_root, image_path) in excluded_images:
            skipped_excluded += 1
            continue

        samples.append(Sample(image=image_path, label=label_path))
        if len(samples) == limit:
            break

    if missing_images:
        preview = "\n".join(str(path) for path in missing_images[:5])
        raise FileNotFoundError(f"{len(missing_images)} labels have no matching image, e.g.\n{preview}")
    if len(samples) < limit and not allow_fewer:
        raise RuntimeError(
            f"Need {limit} usable {camera} labels, found {len(samples)} "
            f"({skipped_empty} empty skipped, {skipped_excluded} excluded skipped). "
            "Continue labeling or rerun with --allow-fewer."
        )
    return samples


def label_for_image(output_root: Path, camera: str, image_path: Path) -> Path:
    return output_root / "labels" / camera / f"{image_path.stem}.txt"


def copy_label(source: Path, target: Path, overwrite: bool) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if overwrite or not target.exists():
        shutil.copy2(source, target)


def write_image(path: Path, image, jpeg_quality: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    params: list[int] = []
    if path.suffix.lower() in {".jpg", ".jpeg"}:
        params = [int(cv2.IMWRITE_JPEG_QUALITY), max(1, min(100, jpeg_quality))]
    if not cv2.imwrite(str(path), image, params):
        raise RuntimeError(f"could not write image: {path}")


def augment_one(
    sample: Sample,
    output_root: Path,
    camera: str,
    variants: list[Variant],
    jpeg_quality: int,
    overwrite: bool,
    dry_run: bool,
) -> GeneratedSample:
    output_image_dir = output_root / "images" / camera
    original_image = output_image_dir / sample.image.name
    augmented_images = tuple(
        output_image_dir / f"{sample.image.stem}__bc_{variant.name}{sample.image.suffix}"
        for variant in variants
    )

    if dry_run:
        return GeneratedSample(
            original=original_image.resolve(),
            augmented=tuple(path.resolve() for path in augmented_images),
        )

    output_image_dir.mkdir(parents=True, exist_ok=True)
    if overwrite or not original_image.exists():
        shutil.copy2(sample.image, original_image)
    copy_label(sample.label, label_for_image(output_root, camera, original_image), overwrite)

    image = cv2.imread(str(sample.image), cv2.IMREAD_COLOR)
    if image is None:
        raise RuntimeError(f"could not read image: {sample.image}")

    for variant, output_image in zip(variants, augmented_images, strict=True):
        if overwrite or not output_image.exists():
            adjusted = cv2.convertScaleAbs(image, alpha=variant.alpha, beta=variant.beta)
            write_image(output_image, adjusted, jpeg_quality)
        copy_label(sample.label, label_for_image(output_root, camera, output_image), overwrite)

    return GeneratedSample(
        original=original_image.resolve(),
        augmented=tuple(path.resolve() for path in augmented_images),
    )


def write_list(path: Path, images: list[Path]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(str(image) for image in images) + "\n", encoding="utf-8")


def write_data_yaml(path: Path, dataset_root: Path, train_txt: Path, val_txt: Path) -> None:
    text = "\n".join(
        [
            f"path: {dataset_root.resolve()}",
            f"train: {train_txt.resolve()}",
            f"val: {val_txt.resolve()}",
            "nc: 1",
            "names:",
            "  0: tennis_ball",
            "",
        ]
    )
    path.write_text(text, encoding="utf-8")


def write_split(
    output_root: Path,
    camera: str,
    limit: int,
    generated: list[GeneratedSample],
    val_ratio: float,
) -> tuple[Path, int, int]:
    if len(generated) < 2:
        raise RuntimeError("Need at least 2 samples to make a train/val split.")
    if not 0 < val_ratio < 0.5:
        raise ValueError("--val-ratio must be > 0 and < 0.5")

    val_count = max(1, round(len(generated) * val_ratio))
    train_groups = generated[:-val_count]
    val_groups = generated[-val_count:]
    train_images = [
        path
        for group in train_groups
        for path in (group.original, *group.augmented)
    ]
    val_images = [group.original for group in val_groups]

    split_dir = output_root / "splits" / f"{camera}_first{limit}_brightness_contrast"
    train_txt = split_dir / "train.txt"
    val_txt = split_dir / "val.txt"
    data_yaml = output_root / "data.yaml"
    write_list(train_txt, train_images)
    write_list(val_txt, val_images)
    write_data_yaml(data_yaml, output_root, train_txt, val_txt)
    return data_yaml, len(train_images), len(val_images)


def main() -> int:
    args = parse_args()
    if args.limit < 1:
        raise ValueError("--limit must be >= 1")
    variants = parse_variants(args.variants)
    samples = collect_samples(
        yolo_root=args.yolo_root,
        camera=args.camera,
        limit=args.limit,
        allow_fewer=args.allow_fewer,
        positive_only=args.positive_only,
    )

    cv2.setNumThreads(1)
    print(f"samples: {len(samples)} {args.camera}")
    print(f"variants: {', '.join(variant.name for variant in variants)}")
    print(f"output: {args.output}")
    print(f"workers: {args.workers}")
    if args.dry_run:
        print("dry run: no files will be changed")

    generated_by_index: list[GeneratedSample | None] = [None] * len(samples)
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                augment_one,
                sample,
                args.output,
                args.camera,
                variants,
                args.jpeg_quality,
                args.overwrite,
                args.dry_run,
            ): index
            for index, sample in enumerate(samples)
        }
        for done, future in enumerate(as_completed(futures), start=1):
            index = futures[future]
            generated_by_index[index] = future.result()
            if done % 100 == 0 or done == len(samples):
                print(f"processed {done}/{len(samples)}")

    generated = [group for group in generated_by_index if group is not None]
    if not args.dry_run:
        data_yaml, train_count, val_count = write_split(
            output_root=args.output,
            camera=args.camera,
            limit=args.limit,
            generated=generated,
            val_ratio=args.val_ratio,
        )
        print(f"train images: {train_count}")
        print(f"val images: {val_count}")
        print(f"Data YAML: {data_yaml}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
