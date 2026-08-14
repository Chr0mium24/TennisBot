from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path


IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


@dataclass(frozen=True)
class LabelIssue:
    path: str
    message: str


@dataclass(frozen=True)
class DatasetReport:
    dataset_root: str
    labels: int
    positives: int
    negatives: int
    images: int
    missing_images: int
    cameras: dict[str, int]
    valid: bool
    issues: list[LabelIssue]

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["issues"] = [asdict(issue) for issue in self.issues]
        return data


def find_matching_image(dataset_root: Path, camera: str, stem: str) -> Path | None:
    image_dir = dataset_root / "images" / camera
    for suffix in IMAGE_SUFFIXES:
        candidate = image_dir / f"{stem}{suffix}"
        if candidate.is_file():
            return candidate
    return None


def validate_label_file(path: Path) -> tuple[bool, str | None]:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return False, None

    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) > 1:
        return True, "expected at most one box"

    parts = lines[0].split()
    if len(parts) != 5:
        return True, "expected YOLO format: class x_center y_center width height"

    try:
        class_id = int(float(parts[0]))
        values = [float(value) for value in parts[1:]]
    except ValueError:
        return True, "label contains a non-numeric value"

    if class_id != 0:
        return True, f"class id must be 0, got {parts[0]}"
    if not all(math.isfinite(value) for value in values):
        return True, "label contains a non-finite coordinate"
    if not all(0.0 <= value <= 1.0 for value in values):
        return True, "coordinates must be normalized to [0, 1]"

    x_center, y_center, width, height = values
    if width <= 0 or height <= 0:
        return True, "width and height must be positive"
    if x_center - width / 2 < 0 or x_center + width / 2 > 1:
        return True, "box extends outside the image horizontally"
    if y_center - height / 2 < 0 or y_center + height / 2 > 1:
        return True, "box extends outside the image vertically"
    return True, None


def validate_dataset(dataset_root: Path, *, require_images: bool = True) -> DatasetReport:
    dataset_root = dataset_root.resolve()
    labels_root = dataset_root / "labels"
    images_root = dataset_root / "images"
    issues: list[LabelIssue] = []
    cameras: Counter[str] = Counter()
    labels = 0
    positives = 0
    negatives = 0
    missing_images = 0

    for label_path in sorted(labels_root.glob("*/*.txt")):
        labels += 1
        camera = label_path.parent.name
        cameras[camera] += 1
        positive, issue = validate_label_file(label_path)
        if positive:
            positives += 1
        else:
            negatives += 1
        if issue:
            issues.append(LabelIssue(path=label_path.relative_to(dataset_root).as_posix(), message=issue))

        if find_matching_image(dataset_root, camera, label_path.stem) is None:
            missing_images += 1
            if require_images:
                issues.append(
                    LabelIssue(
                        path=label_path.relative_to(dataset_root).as_posix(),
                        message="missing matching image",
                    )
                )

    image_count = 0
    if images_root.exists():
        image_count = sum(
            1
            for path in images_root.rglob("*")
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        )

    if labels == 0:
        issues.append(LabelIssue(path=labels_root.relative_to(dataset_root).as_posix(), message="no labels found"))

    return DatasetReport(
        dataset_root=str(dataset_root),
        labels=labels,
        positives=positives,
        negatives=negatives,
        images=image_count,
        missing_images=missing_images,
        cameras=dict(sorted(cameras.items())),
        valid=not issues,
        issues=issues,
    )


def write_dataset_report(report: DatasetReport, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
