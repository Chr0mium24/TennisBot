#!/usr/bin/env python3
"""Prepare a YOLO split or train from an existing data.yaml with CUDA."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import yaml


IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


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


def parse_args() -> argparse.Namespace:
    yolo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yolo-root", type=Path, default=yolo_root / "dataset")
    parser.add_argument("--camera", default="cam1", choices=("cam1", "cam2"))
    parser.add_argument("--limit", type=int, default=700)
    parser.add_argument("--val-ratio", type=float, default=0.1)
    parser.add_argument("--allow-fewer", action="store_true")
    parser.add_argument("--positive-only", action="store_true", help="Skip empty negative labels.")
    parser.add_argument("--model", default="yolo26n.pt")
    parser.add_argument("--epochs", type=int, default=120)
    parser.add_argument("--imgsz", type=int, default=1280)
    parser.add_argument("--batch", default="auto")
    parser.add_argument("--device", default="0")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--patience", type=int, default=30)
    parser.add_argument("--project", type=Path, default=yolo_root / "runs" / "training")
    parser.add_argument("--name", default="yolo26n_cam1_first700")
    parser.add_argument("--split-name", default="cam1_first700")
    parser.add_argument("--data-yaml", type=Path, help="Use an existing YOLO data.yaml and skip split preparation.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--dry-run", action="store_true", help="Prepare files and print the train call only.")
    return parser.parse_args()


def image_for_label(yolo_root: Path, camera: str, label_path: Path) -> Path | None:
    image_dir = yolo_root / "images" / camera
    stem = label_path.stem
    for suffix in IMAGE_SUFFIXES:
        candidate = image_dir / f"{stem}{suffix}"
        if candidate.exists():
            return candidate
    return None


def validate_label(label_path: Path, include_empty: bool) -> bool:
    text = label_path.read_text(encoding="utf-8").strip()
    if not text:
        return include_empty

    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) > 1:
        raise ValueError(f"{label_path} has {len(lines)} boxes; this dataset expects at most one.")

    parts = lines[0].split()
    if len(parts) != 5:
        raise ValueError(f"{label_path} is not YOLO bbox format: {lines[0]}")

    class_id = int(float(parts[0]))
    if class_id != 0:
        raise ValueError(f"{label_path} class id must be 0, got {parts[0]}")

    values = [float(value) for value in parts[1:]]
    x_center, y_center, width, height = values
    if not all(math.isfinite(value) for value in values):
        raise ValueError(f"{label_path} contains a non-finite coordinate.")
    if not all(0.0 <= value <= 1.0 for value in values):
        raise ValueError(f"{label_path} coordinates must be normalized to [0, 1].")
    if width <= 0 or height <= 0:
        raise ValueError(f"{label_path} width and height must be positive.")
    if x_center - width / 2 < 0 or x_center + width / 2 > 1:
        raise ValueError(f"{label_path} box extends outside the image horizontally.")
    if y_center - height / 2 < 0 or y_center + height / 2 > 1:
        raise ValueError(f"{label_path} box extends outside the image vertically.")
    return True


def collect_samples(args: argparse.Namespace) -> list[Path]:
    labels_dir = args.yolo_root / "labels" / args.camera
    if not labels_dir.exists():
        raise FileNotFoundError(labels_dir)

    images: list[Path] = []
    missing_images: list[Path] = []
    skipped_empty = 0
    skipped_excluded = 0
    excluded_images = read_excluded_images(args.yolo_root)
    for label_path in sorted(labels_dir.glob("*.txt")):
        keep = validate_label(label_path, include_empty=not args.positive_only)
        if not keep:
            skipped_empty += 1
            continue

        image_path = image_for_label(args.yolo_root, args.camera, label_path)
        if image_path is None:
            missing_images.append(label_path)
            continue
        if image_rel_path(args.yolo_root, image_path) in excluded_images:
            skipped_excluded += 1
            continue
        images.append(image_path.resolve())

    if missing_images:
        preview = "\n".join(str(path) for path in missing_images[:5])
        raise FileNotFoundError(f"{len(missing_images)} labels have no matching image, e.g.\n{preview}")

    if len(images) < args.limit and not args.allow_fewer:
        raise RuntimeError(
            f"Need {args.limit} usable {args.camera} labels, found {len(images)} "
            f"({skipped_empty} empty skipped, {skipped_excluded} excluded skipped). "
            "Continue labeling or rerun with --allow-fewer."
        )

    return images[: args.limit]


def write_list(path: Path, images: list[Path]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(str(image) for image in images) + "\n", encoding="utf-8")


def write_data_yaml(path: Path, yolo_root: Path, train_txt: Path, val_txt: Path) -> None:
    text = "\n".join(
        [
            f"path: {yolo_root.resolve()}",
            f"train: {train_txt.resolve()}",
            f"val: {val_txt.resolve()}",
            "nc: 1",
            "names:",
            "  0: tennis_ball",
            "",
        ]
    )
    path.write_text(text, encoding="utf-8")


def prepare_split(args: argparse.Namespace) -> tuple[Path, int, int]:
    images = collect_samples(args)
    if len(images) < 2:
        raise RuntimeError("Need at least 2 images to make a train/val split.")
    if not 0 < args.val_ratio < 0.5:
        raise ValueError("--val-ratio must be > 0 and < 0.5")

    val_count = max(1, round(len(images) * args.val_ratio))
    train_images = images[:-val_count]
    val_images = images[-val_count:]

    split_dir = args.yolo_root / "splits" / args.split_name
    train_txt = split_dir / "train.txt"
    val_txt = split_dir / "val.txt"
    data_yaml = split_dir / "data.yaml"
    write_list(train_txt, train_images)
    write_list(val_txt, val_images)
    write_data_yaml(data_yaml, args.yolo_root, train_txt, val_txt)
    return data_yaml, len(train_images), len(val_images)


def check_cuda(device: str) -> None:
    if device.lower() == "cpu":
        raise RuntimeError("This script is for CUDA training; pass --device 0 after CUDA is available.")

    import torch

    if not torch.cuda.is_available():
        raise RuntimeError(
            "CUDA is not available in this uv environment. Check the NVIDIA driver/container/GPU passthrough, "
            "then rerun with `uv run python -c \"import torch; print(torch.cuda.is_available())\"`."
        )

    try:
        device_index = int(device.split(",")[0])
    except ValueError as exc:
        raise ValueError(f"--device must start with a CUDA index like 0, got {device!r}") from exc
    if device_index >= torch.cuda.device_count():
        raise RuntimeError(f"CUDA device {device_index} not found; count={torch.cuda.device_count()}.")
    print(f"CUDA device {device_index}: {torch.cuda.get_device_name(device_index)}")


def train(args: argparse.Namespace, data_yaml: Path) -> None:
    check_cuda(args.device)

    from ultralytics import YOLO

    batch: int | float
    batch = -1 if args.batch == "auto" else int(args.batch)
    training_data_yaml = resolve_data_yaml_for_training(data_yaml, args.project, args.name)
    model = YOLO(args.model)
    model.train(
        data=str(training_data_yaml),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=batch,
        device=args.device,
        workers=args.workers,
        patience=args.patience,
        project=str(args.project),
        name=args.name,
        seed=args.seed,
        exist_ok=True,
    )


def resolve_data_yaml_for_training(data_yaml: Path, project: Path, name: str) -> Path:
    raw = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{data_yaml} must contain a YAML mapping.")

    output_dir = project / "_resolved_datasets" / name
    output_dir.mkdir(parents=True, exist_ok=True)

    resolved = dict(raw)
    for key in ("train", "val", "test", "minival"):
        value = raw.get(key)
        if isinstance(value, str):
            candidate = (data_yaml.parent / value).resolve()
            if candidate.is_file() and candidate.suffix == ".txt":
                target = output_dir / f"{key}.txt"
                target.write_text(resolve_image_list(candidate), encoding="utf-8")
                resolved[key] = str(target.resolve())

    target_yaml = output_dir / "data.yaml"
    target_yaml.write_text(yaml.safe_dump(resolved, sort_keys=False), encoding="utf-8")
    print(f"Resolved data YAML: {target_yaml}")
    return target_yaml


def resolve_image_list(path: Path) -> str:
    lines: list[str] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("./"):
            image_path = path.parent / line[2:]
        else:
            image_path = Path(line)
            if not image_path.is_absolute():
                image_path = path.parent / image_path
        lines.append(str(image_path.resolve()))
    return "\n".join(lines) + "\n"


def main() -> int:
    args = parse_args()
    if args.data_yaml is None:
        data_yaml, train_count, val_count = prepare_split(args)
        total = train_count + val_count
        print(f"Prepared {total} {args.camera} images: train={train_count}, val={val_count}")
    else:
        data_yaml = args.data_yaml
        if not data_yaml.is_file():
            raise FileNotFoundError(data_yaml)
        print("Using existing data YAML; split preparation was skipped.")
    print(f"Data YAML: {data_yaml}")
    print(f"Model: {args.model}")

    if args.dry_run:
        print("Dry run only; training was not started.")
        return 0

    train(args, data_yaml)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
