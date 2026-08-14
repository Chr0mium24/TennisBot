#!/usr/bin/env python3
"""Create a portable ZIP bundle for training this YOLO dataset elsewhere."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile


IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
EXCLUDED_PARTS = {
    "__pycache__",
    ".venv-yolo-cu128",
    "exports",
    "runs",
    "splits",
}
EXCLUDED_SUFFIXES = {
    ".pyc",
    ".tmp",
}


def read_excluded_images(yolo_root: Path) -> set[str]:
    path = yolo_root / "dataset" / "excluded_images.txt"
    if not path.is_file():
        return set()
    excluded: set[str] = set()
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#"):
            excluded.add(line)
    return excluded


def image_rel_path(yolo_root: Path, image_path: Path) -> str:
    return image_path.relative_to(yolo_root / "dataset" / "images").as_posix()


def parse_args() -> argparse.Namespace:
    yolo_root = Path(__file__).resolve().parents[1]
    default_name = f"tennisbotcv_yolo_{datetime.now():%Y%m%d_%H%M%S}.zip"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yolo-root", type=Path, default=yolo_root)
    parser.add_argument("--output", type=Path, default=yolo_root / "exports" / default_name)
    parser.add_argument("--no-images", action="store_true", help="Only package labels and scripts.")
    parser.add_argument(
        "--camera",
        default="cam1",
        choices=("cam1", "cam2"),
        help="Camera folder used when --limit is set.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Package only the first N labeled samples from --camera.",
    )
    parser.add_argument(
        "--allow-fewer",
        action="store_true",
        help="Allow packaging fewer than --limit samples if not enough labels exist.",
    )
    return parser.parse_args()


def image_for_label(yolo_root: Path, camera: str, label_path: Path) -> Path | None:
    image_dir = yolo_root / "dataset" / "images" / camera
    for suffix in IMAGE_SUFFIXES:
        candidate = image_dir / f"{label_path.stem}{suffix}"
        if candidate.exists():
            return candidate
    return None


def collect_limited_dataset_files(
    yolo_root: Path,
    camera: str,
    limit: int,
    include_images: bool,
    allow_fewer: bool,
) -> set[Path]:
    labels_dir = yolo_root / "dataset" / "labels" / camera
    if not labels_dir.exists():
        raise FileNotFoundError(labels_dir)

    label_paths = sorted(labels_dir.glob("*.txt"))

    selected: set[Path] = set()
    missing_images: list[Path] = []
    excluded_images = read_excluded_images(yolo_root)
    for label_path in label_paths:
        image_path = image_for_label(yolo_root, camera, label_path)
        if image_path is None:
            missing_images.append(label_path)
            continue
        if image_rel_path(yolo_root, image_path) in excluded_images:
            continue

        selected.add(label_path.relative_to(yolo_root))
        if include_images:
            selected.add(image_path.relative_to(yolo_root))
        if len([path for path in selected if path.parts[:3] == ("dataset", "labels", camera)]) == limit:
            break

    selected_labels = [path for path in selected if path.parts[:3] == ("dataset", "labels", camera)]
    if len(selected_labels) < limit and not allow_fewer:
        raise RuntimeError(
            f"Need {limit} usable {camera} labels, found {len(selected_labels)} "
            f"({len(excluded_images)} excluded configured). Continue labeling or rerun with --allow-fewer."
        )

    if missing_images:
        preview = "\n".join(str(path) for path in missing_images[:5])
        raise FileNotFoundError(f"{len(missing_images)} labels have no matching image, e.g.\n{preview}")

    return selected


def should_include(
    path: Path,
    yolo_root: Path,
    include_images: bool,
    selected_dataset_files: set[Path] | None,
) -> bool:
    rel = path.relative_to(yolo_root)
    if any(part in EXCLUDED_PARTS for part in rel.parts):
        return False
    if path.suffix in EXCLUDED_SUFFIXES:
        return False
    if len(rel.parts) >= 2 and rel.parts[0] == "dataset" and rel.parts[1] in {"images", "labels"}:
        if not include_images and rel.parts[1] == "images":
            return False
        if selected_dataset_files is not None:
            return rel in selected_dataset_files
        return True
    return True


def iter_files(
    yolo_root: Path,
    include_images: bool,
    selected_dataset_files: set[Path] | None,
) -> list[Path]:
    return [
        path
        for path in sorted(yolo_root.rglob("*"))
        if path.is_file()
        and should_include(path, yolo_root, include_images, selected_dataset_files)
    ]


def main() -> int:
    args = parse_args()
    if not args.yolo_root.exists():
        raise FileNotFoundError(args.yolo_root)

    include_images = not args.no_images
    if args.limit is not None and args.limit < 1:
        raise ValueError("--limit must be >= 1")

    selected_dataset_files: set[Path] | None = None
    if args.limit is not None:
        selected_dataset_files = collect_limited_dataset_files(
            yolo_root=args.yolo_root,
            camera=args.camera,
            limit=args.limit,
            include_images=include_images,
            allow_fewer=args.allow_fewer,
        )

    files = iter_files(args.yolo_root, include_images, selected_dataset_files)
    args.output.parent.mkdir(parents=True, exist_ok=True)

    with ZipFile(args.output, mode="w", compression=ZIP_STORED, allowZip64=True) as zf:
        for index, path in enumerate(files, start=1):
            arcname = Path("yolo") / path.relative_to(args.yolo_root)
            zf.write(path, arcname.as_posix())
            if index % 500 == 0:
                print(f"packed {index}/{len(files)} files")

    size_gb = args.output.stat().st_size / (1024**3)
    print(f"ZIP: {args.output}")
    print(f"files: {len(files)}")
    if args.limit is not None:
        divisor = 2 if include_images else 1
        print(f"samples: {len(selected_dataset_files or []) // divisor} {args.camera}")
    print(f"size: {size_gb:.2f} GiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
