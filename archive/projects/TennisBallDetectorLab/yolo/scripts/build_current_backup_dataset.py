#!/usr/bin/env python3
"""Build YOLO dataset manifests for current labels plus the low-bitrate backup."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path


IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CURRENT_ROOT = REPO_ROOT / "yolo" / "dataset"
DEFAULT_BACKUP_ROOT = REPO_ROOT / "yolo" / "dataset_backup_20260528_002512"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "yolo" / "dataset_configs" / "current_plus_low_bitrate_backup"


@dataclass(frozen=True)
class DatasetSource:
    name: str
    root: Path


@dataclass(frozen=True)
class Sample:
    source: str
    camera: str
    session: str
    image: Path
    label: Path
    positive: bool


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current-root", type=Path, default=DEFAULT_CURRENT_ROOT)
    parser.add_argument("--backup-root", type=Path, default=DEFAULT_BACKUP_ROOT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--camera", choices=("all", "cam1", "cam2"), default="all")
    parser.add_argument("--val-ratio", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--positive-only", action="store_true", help="Skip empty negative labels.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and print the split without writing files.")
    return parser.parse_args()


def read_excluded_images(dataset_root: Path) -> set[str]:
    path = dataset_root / "excluded_images.txt"
    if not path.is_file():
        return set()
    excluded: set[str] = set()
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#"):
            excluded.add(line)
    return excluded


def image_for_label(dataset_root: Path, camera: str, label_path: Path) -> Path | None:
    image_dir = dataset_root / "images" / camera
    for suffix in IMAGE_SUFFIXES:
        candidate = image_dir / f"{label_path.stem}{suffix}"
        if candidate.exists():
            return candidate.resolve()
    return None


def image_rel_path(dataset_root: Path, image_path: Path) -> str:
    return image_path.relative_to(dataset_root / "images").as_posix()


def validate_label(label_path: Path) -> bool:
    text = label_path.read_text(encoding="utf-8").strip()
    if not text:
        return False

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
    if not all(math.isfinite(value) for value in values):
        raise ValueError(f"{label_path} contains a non-finite coordinate.")
    if not all(0.0 <= value <= 1.0 for value in values):
        raise ValueError(f"{label_path} coordinates must be normalized to [0, 1].")
    _x_center, _y_center, width, height = values
    if width <= 0 or height <= 0:
        raise ValueError(f"{label_path} width and height must be positive.")
    return True


def session_from_label(label_path: Path) -> str:
    stem = label_path.stem
    if "_frame_" in stem:
        return stem.rsplit("_frame_", maxsplit=1)[0]
    return stem


def collect_samples(source: DatasetSource, camera_filter: str, positive_only: bool) -> list[Sample]:
    if not source.root.exists():
        raise FileNotFoundError(source.root)

    samples: list[Sample] = []
    missing_images: list[Path] = []
    excluded_images = read_excluded_images(source.root)
    skipped_empty = 0
    skipped_excluded = 0

    cameras = ("cam1", "cam2") if camera_filter == "all" else (camera_filter,)
    for camera in cameras:
        labels_dir = source.root / "labels" / camera
        if not labels_dir.exists():
            continue

        for label_path in sorted(labels_dir.glob("*.txt")):
            positive = validate_label(label_path)
            if positive_only and not positive:
                skipped_empty += 1
                continue

            image_path = image_for_label(source.root, camera, label_path)
            if image_path is None:
                missing_images.append(label_path)
                continue
            if image_rel_path(source.root, image_path) in excluded_images:
                skipped_excluded += 1
                continue

            samples.append(
                Sample(
                    source=source.name,
                    camera=camera,
                    session=session_from_label(label_path),
                    image=image_path,
                    label=label_path.resolve(),
                    positive=positive,
                )
            )

    if missing_images:
        preview = "\n".join(str(path) for path in missing_images[:8])
        raise FileNotFoundError(f"{len(missing_images)} labels have no matching image, e.g.\n{preview}")

    print(
        f"{source.name}: collected={len(samples)} "
        f"skipped_empty={skipped_empty} skipped_excluded={skipped_excluded}"
    )
    return samples


def stable_hash(value: str, seed: int) -> str:
    return hashlib.sha256(f"{seed}:{value}".encode("utf-8")).hexdigest()


def split_samples(samples: list[Sample], val_ratio: float, seed: int) -> tuple[list[Sample], list[Sample]]:
    if not 0 < val_ratio < 0.5:
        raise ValueError("--val-ratio must be > 0 and < 0.5")

    grouped: dict[tuple[str, str, str], list[Sample]] = defaultdict(list)
    for sample in samples:
        grouped[(sample.source, sample.camera, sample.session)].append(sample)

    by_source_camera: dict[tuple[str, str], list[tuple[tuple[str, str, str], list[Sample]]]] = defaultdict(list)
    for key, group_samples in grouped.items():
        source, camera, _session = key
        by_source_camera[(source, camera)].append((key, group_samples))

    val_groups: set[tuple[str, str, str]] = set()
    for source_camera, groups in sorted(by_source_camera.items()):
        total = sum(len(group_samples) for _key, group_samples in groups)
        if len(groups) < 2 or total < 2:
            continue

        target = max(1, round(total * val_ratio))
        selected = 0
        selected_groups = 0
        ordered = sorted(groups, key=lambda item: stable_hash("|".join(item[0]), seed))
        for key, group_samples in ordered:
            remaining_train = total - selected - len(group_samples)
            if remaining_train <= 0:
                continue
            val_groups.add(key)
            selected += len(group_samples)
            selected_groups += 1
            if selected >= target:
                break

        print(f"{source_camera[0]}/{source_camera[1]}: val_groups={selected_groups} target={target}")

    train_samples: list[Sample] = []
    val_samples: list[Sample] = []
    for sample in samples:
        key = (sample.source, sample.camera, sample.session)
        if key in val_groups:
            val_samples.append(sample)
        else:
            train_samples.append(sample)

    if not train_samples or not val_samples:
        raise RuntimeError(f"Invalid split: train={len(train_samples)} val={len(val_samples)}")
    return train_samples, val_samples


def repo_rel(path: Path) -> str:
    return path.resolve().relative_to(REPO_ROOT).as_posix()


def train_txt_line(output_dir: Path, image_path: Path) -> str:
    rel = os.path.relpath(image_path.resolve(), output_dir.resolve()).replace(os.sep, "/")
    return f"./{rel}"


def write_data_yaml(output_dir: Path) -> None:
    text = "\n".join(
        [
            "train: train.txt",
            "val: val.txt",
            "nc: 1",
            "names:",
            "  0: tennis_ball",
            "",
        ]
    )
    (output_dir / "data.yaml").write_text(text, encoding="utf-8")


def write_split(path: Path, output_dir: Path, samples: list[Sample]) -> None:
    lines = [train_txt_line(output_dir, sample.image) for sample in samples]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def summarize(samples: list[Sample]) -> dict[str, object]:
    counts: Counter[tuple[str, str, str]] = Counter()
    sessions: Counter[tuple[str, str]] = Counter()
    for sample in samples:
        state = "positive" if sample.positive else "negative"
        counts[(sample.source, sample.camera, state)] += 1
        sessions[(sample.source, sample.camera)] += 1
    return {
        "total": len(samples),
        "by_source_camera_state": {
            f"{source}/{camera}/{state}": count for (source, camera, state), count in sorted(counts.items())
        },
        "by_source_camera": {
            f"{source}/{camera}": count for (source, camera), count in sorted(sessions.items())
        },
    }


def write_manifest(output_dir: Path, train_samples: list[Sample], val_samples: list[Sample]) -> None:
    rows: list[dict[str, object]] = []
    for split_name, samples in (("train", train_samples), ("val", val_samples)):
        for sample in samples:
            rows.append(
                {
                    "split": split_name,
                    "source": sample.source,
                    "camera": sample.camera,
                    "session": sample.session,
                    "positive": int(sample.positive),
                    "image": repo_rel(sample.image),
                    "label": repo_rel(sample.label),
                }
            )

    with (output_dir / "manifest.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["split", "source", "camera", "session", "positive", "image", "label"],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def write_metadata(output_dir: Path, train_samples: list[Sample], val_samples: list[Sample], args: argparse.Namespace) -> None:
    train_sessions = sorted({(sample.source, sample.camera, sample.session) for sample in train_samples})
    val_sessions = sorted({(sample.source, sample.camera, sample.session) for sample in val_samples})
    metadata = {
        "description": "Current YOLO labels plus the low-bitrate backup labels.",
        "current_root": repo_rel(args.current_root),
        "backup_root": repo_rel(args.backup_root),
        "camera": args.camera,
        "val_ratio": args.val_ratio,
        "seed": args.seed,
        "positive_only": args.positive_only,
        "train": summarize(train_samples),
        "val": summarize(val_samples),
        "train_sessions": ["/".join(item) for item in train_sessions],
        "val_sessions": ["/".join(item) for item in val_sessions],
    }
    (output_dir / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


def write_outputs(output_dir: Path, train_samples: list[Sample], val_samples: list[Sample], args: argparse.Namespace) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    write_data_yaml(output_dir)
    write_split(output_dir / "train.txt", output_dir, train_samples)
    write_split(output_dir / "val.txt", output_dir, val_samples)
    write_manifest(output_dir, train_samples, val_samples)
    write_metadata(output_dir, train_samples, val_samples, args)


def main() -> int:
    args = parse_args()
    if args.output_dir == DEFAULT_OUTPUT_DIR and args.camera != "all":
        args.output_dir = DEFAULT_OUTPUT_DIR.parent / f"{DEFAULT_OUTPUT_DIR.name}_{args.camera}"

    sources = [
        DatasetSource("current", args.current_root.resolve()),
        DatasetSource("low_bitrate_backup_20260528_002512", args.backup_root.resolve()),
    ]
    samples: list[Sample] = []
    for source in sources:
        samples.extend(collect_samples(source, camera_filter=args.camera, positive_only=args.positive_only))

    train_samples, val_samples = split_samples(samples, val_ratio=args.val_ratio, seed=args.seed)
    print(f"merged: train={len(train_samples)} val={len(val_samples)} total={len(samples)}")

    if args.dry_run:
        print("Dry run only; no files were written.")
        return 0

    write_outputs(args.output_dir.resolve(), train_samples, val_samples, args)
    print(f"Wrote {args.output_dir / 'data.yaml'}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
