from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .dataset import validate_dataset


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def copy_optional(source: Path | None, target: Path) -> dict[str, object] | None:
    if source is None:
        return None
    source = source.expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return {
        "path": target.name,
        "source": str(source),
        "bytes": target.stat().st_size,
        "sha256": sha256_file(target),
    }


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def export_detector_package(
    output_dir: Path,
    *,
    dataset_root: Path,
    model_pt: Path | None = None,
    model_onnx: Path | None = None,
    model_rknn: Path | None = None,
    eval_report: Path | None = None,
    eval_metrics: Path | None = None,
    package_name: str = "tennis_ball_detector",
) -> Path:
    output_dir = output_dir.resolve()
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)

    models = {
        "pt": copy_optional(model_pt, output_dir / "model.pt"),
        "onnx": copy_optional(model_onnx, output_dir / "model.onnx"),
        "rknn": copy_optional(model_rknn, output_dir / "model.rknn"),
    }

    labels = {
        "0": "tennis_ball",
        "format": "YOLO detect normalized xywh",
    }
    preprocessing = {
        "input_color": "BGR or RGB as required by runtime adapter",
        "resize": {"imgsz": 1280, "letterbox": True},
        "normalization": "Ultralytics YOLO default",
    }
    postprocessing = {
        "task": "single-class tennis ball detection",
        "class_id": 0,
        "confidence_threshold": 0.05,
        "nms_iou_threshold": 0.5,
        "output": "best tennis_ball box per frame unless runtime keeps multiple candidates",
    }
    write_json(output_dir / "labels.json", labels)
    write_json(output_dir / "preprocessing.json", preprocessing)
    write_json(output_dir / "postprocessing.json", postprocessing)

    dataset_report = validate_dataset(dataset_root, require_images=False)
    metadata = {
        "name": package_name,
        "version": "0.1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "models": models,
        "dataset_summary": {
            "labels": dataset_report.labels,
            "positives": dataset_report.positives,
            "negatives": dataset_report.negatives,
            "images": dataset_report.images,
            "missing_images": dataset_report.missing_images,
            "cameras": dataset_report.cameras,
        },
        "runtime_contract": {
            "consumer": "TennisBotCV",
            "required_files": [
                "metadata.json",
                "labels.json",
                "preprocessing.json",
                "postprocessing.json",
            ],
            "optional_model_files": ["model.pt", "model.onnx", "model.rknn"],
        },
    }
    write_json(output_dir / "metadata.json", metadata)

    if eval_report is not None:
        shutil.copy2(eval_report, output_dir / "eval_report.md")
    else:
        (output_dir / "eval_report.md").write_text(
            "# Evaluation Report\n\nNo model evaluation report was supplied for this package.\n",
            encoding="utf-8",
        )

    if eval_metrics is not None:
        shutil.copy2(eval_metrics, output_dir / "eval_metrics.json")
    else:
        write_json(
            output_dir / "eval_metrics.json",
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "note": "No model evaluation metrics were supplied for this package.",
                "dataset": dataset_report.to_dict(),
            },
        )

    manifest = {
        "files": sorted(path.name for path in output_dir.iterdir() if path.is_file()),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    write_json(output_dir / "package_manifest.json", manifest)
    return output_dir
