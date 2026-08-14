#!/usr/bin/env python3
"""Export a trained YOLO detector to RKNN with post-training quantization."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import yaml


IMAGE_SUFFIXES = {".bmp", ".jpeg", ".jpg", ".png", ".webp"}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def parse_args() -> argparse.Namespace:
    root = repo_root()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        type=Path,
        default=root / "yolo/models/yolo/best.pt",
        help="Trained YOLO .pt or already-exported .onnx model.",
    )
    parser.add_argument(
        "--data-yaml",
        type=Path,
        default=root / "yolo/dataset_configs/current_plus_low_bitrate_backup/data.yaml",
        help="YOLO data.yaml used to collect representative calibration images.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=root / "yolo/runs/rknn_ptq",
        help="Directory for ONNX, RKNN, calibration list, and manifest outputs.",
    )
    parser.add_argument("--target-platform", default="rk3576")
    parser.add_argument("--imgsz", type=int, default=1280)
    parser.add_argument("--opset", type=int, default=12)
    parser.add_argument("--calibration-count", type=int, default=200)
    parser.add_argument(
        "--calibration-splits",
        nargs="+",
        default=("val", "train"),
        help="data.yaml entries to sample for PTQ calibration.",
    )
    parser.add_argument(
        "--quantized-dtype",
        default="w8a8",
        help="RKNN quantized dtype. For RK3576 INT8 PTQ, keep the default w8a8.",
    )
    parser.add_argument("--float-dtype", default="float16")
    parser.add_argument(
        "--no-quantization",
        action="store_true",
        help="Build an RKNN model without PTQ. Useful for FP16 conversion checks.",
    )
    parser.add_argument("--onnx-output", type=Path)
    parser.add_argument("--rknn-output", type=Path)
    parser.add_argument(
        "--skip-rknn",
        action="store_true",
        help="Only export ONNX and write the calibration dataset list.",
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing generated files.")
    parser.add_argument("--verbose", action="store_true", help="Enable RKNN verbose logs.")
    return parser.parse_args()


def resolve_existing_path(path: Path, *, label: str) -> Path:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"{label} not found: {resolved}")
    return resolved


def default_onnx_path(args: argparse.Namespace, model_path: Path) -> Path:
    if args.onnx_output is not None:
        return args.onnx_output.expanduser().resolve()
    return (args.output_dir / f"{model_path.stem}_{args.target_platform}_{args.imgsz}.onnx").resolve()


def default_rknn_path(args: argparse.Namespace, model_path: Path) -> Path:
    if args.rknn_output is not None:
        return args.rknn_output.expanduser().resolve()
    dtype = "fp16" if args.no_quantization else args.quantized_dtype
    return (args.output_dir / f"{model_path.stem}_{args.target_platform}_{dtype}.rknn").resolve()


def export_onnx(args: argparse.Namespace, model_path: Path, onnx_path: Path) -> Path:
    if model_path.suffix.lower() == ".onnx":
        return model_path

    if model_path.suffix.lower() != ".pt":
        raise ValueError(f"Expected a .pt or .onnx model, got: {model_path}")

    if onnx_path.exists() and not args.force:
        print(f"Using existing ONNX: {onnx_path}")
        return onnx_path

    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise RuntimeError("Ultralytics is required to export .pt models to ONNX.") from exc

    onnx_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"Exporting ONNX from {model_path}")
    exported = YOLO(str(model_path)).export(
        format="onnx",
        imgsz=args.imgsz,
        opset=args.opset,
        simplify=True,
        dynamic=False,
        nms=False,
    )
    exported_path = Path(str(exported)).expanduser().resolve()
    if exported_path != onnx_path:
        shutil.copy2(exported_path, onnx_path)
    print(f"ONNX: {onnx_path}")
    return onnx_path


def path_from_line(base_dir: Path, raw_line: str) -> Path:
    line = raw_line.strip()
    if not line:
        raise ValueError("Empty path line")
    path = Path(line)
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve()


def iter_image_paths_from_entry(data_yaml: Path, entry: object) -> Iterable[Path]:
    if isinstance(entry, (list, tuple)):
        for item in entry:
            yield from iter_image_paths_from_entry(data_yaml, item)
        return

    if not isinstance(entry, str):
        raise ValueError(f"Unsupported data.yaml entry type: {entry!r}")

    source = path_from_line(data_yaml.parent, entry)
    if source.is_file() and source.suffix == ".txt":
        for raw_line in source.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            yield path_from_line(source.parent, line)
        return

    if source.is_dir():
        for image_path in sorted(source.rglob("*")):
            if image_path.suffix.lower() in IMAGE_SUFFIXES:
                yield image_path.resolve()
        return

    if source.suffix.lower() in IMAGE_SUFFIXES:
        yield source.resolve()
        return

    raise FileNotFoundError(f"Cannot resolve calibration source from data.yaml: {source}")


def collect_calibration_images(args: argparse.Namespace, data_yaml: Path) -> list[Path]:
    if args.calibration_count < 1:
        raise ValueError("--calibration-count must be at least 1")

    data = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{data_yaml} must contain a YAML mapping.")

    all_images: list[Path] = []
    seen: set[Path] = set()
    missing = 0
    for split in args.calibration_splits:
        if split not in data:
            raise KeyError(f"{data_yaml} has no split named {split!r}")
        for image_path in iter_image_paths_from_entry(data_yaml, data[split]):
            if image_path.suffix.lower() not in IMAGE_SUFFIXES:
                continue
            if not image_path.is_file():
                missing += 1
                continue
            if image_path not in seen:
                seen.add(image_path)
                all_images.append(image_path)

    if not all_images:
        raise RuntimeError(
            f"No calibration images found from {data_yaml} splits {args.calibration_splits}."
        )

    if len(all_images) <= args.calibration_count:
        return all_images

    last = len(all_images) - 1
    if args.calibration_count == 1:
        return [all_images[0]]
    indexes = {round(index * last / (args.calibration_count - 1)) for index in range(args.calibration_count)}
    selected = [all_images[index] for index in sorted(indexes)]
    print(
        f"Selected {len(selected)} calibration images from {len(all_images)} candidates"
        + (f"; skipped {missing} missing paths" if missing else "")
    )
    return selected


def write_calibration_dataset(args: argparse.Namespace, data_yaml: Path) -> Path:
    calibration_images = collect_calibration_images(args, data_yaml)
    dataset_path = (args.output_dir / "calibration_dataset.txt").resolve()
    dataset_path.parent.mkdir(parents=True, exist_ok=True)
    dataset_text = "\n".join(str(path) for path in calibration_images) + "\n"
    dataset_path.write_text(dataset_text, encoding="utf-8")
    print(f"Calibration dataset: {dataset_path} ({len(calibration_images)} images)")
    return dataset_path


def build_rknn(args: argparse.Namespace, onnx_path: Path, dataset_path: Path, rknn_path: Path) -> None:
    if rknn_path.exists() and not args.force:
        print(f"Using existing RKNN: {rknn_path}")
        return

    try:
        from rknn.api import RKNN
    except ImportError as exc:
        raise RuntimeError(
            "RKNN-Toolkit2 is required for RKNN export. "
            "Run with: uv run --with rknn-toolkit2 --with torchvision==0.19.0 "
            "--with onnx==1.17.0 python yolo/scripts/export_yolov8n_rknn_ptq.py"
        ) from exc

    rknn_path.parent.mkdir(parents=True, exist_ok=True)
    rknn = RKNN(verbose=args.verbose)
    try:
        print(f"Configuring RKNN for {args.target_platform}")
        rknn.config(
            mean_values=[[0, 0, 0]],
            std_values=[[255, 255, 255]],
            target_platform=args.target_platform,
            quantized_dtype=args.quantized_dtype,
            float_dtype=args.float_dtype,
        )

        print(f"Loading ONNX: {onnx_path}")
        ret = rknn.load_onnx(model=str(onnx_path))
        if ret != 0:
            raise RuntimeError(f"rknn.load_onnx failed with code {ret}")

        do_quantization = not args.no_quantization
        print("Building RKNN" + (" with PTQ" if do_quantization else " without PTQ"))
        ret = rknn.build(
            do_quantization=do_quantization,
            dataset=str(dataset_path) if do_quantization else None,
        )
        if ret != 0:
            raise RuntimeError(f"rknn.build failed with code {ret}")

        print(f"Exporting RKNN: {rknn_path}")
        ret = rknn.export_rknn(str(rknn_path))
        if ret != 0:
            raise RuntimeError(f"rknn.export_rknn failed with code {ret}")
    finally:
        rknn.release()


def write_manifest(
    args: argparse.Namespace,
    model_path: Path,
    data_yaml: Path,
    onnx_path: Path,
    dataset_path: Path,
    rknn_path: Path | None,
) -> None:
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": str(model_path),
        "data_yaml": str(data_yaml),
        "onnx": str(onnx_path),
        "rknn": str(rknn_path) if rknn_path is not None else None,
        "target_platform": args.target_platform,
        "imgsz": args.imgsz,
        "opset": args.opset,
        "post_training_quantization": not args.no_quantization,
        "quantized_dtype": args.quantized_dtype,
        "float_dtype": args.float_dtype,
        "calibration_dataset": str(dataset_path),
        "calibration_count": len(dataset_path.read_text(encoding="utf-8").splitlines()),
        "calibration_splits": list(args.calibration_splits),
    }
    manifest_path = (args.output_dir / "manifest.json").resolve()
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Manifest: {manifest_path}")


def main() -> int:
    args = parse_args()
    model_path = resolve_existing_path(args.model, label="model")
    data_yaml = resolve_existing_path(args.data_yaml, label="data YAML")
    args.output_dir = args.output_dir.expanduser().resolve()

    onnx_path = default_onnx_path(args, model_path)
    rknn_path = None if args.skip_rknn else default_rknn_path(args, model_path)

    onnx_path = export_onnx(args, model_path, onnx_path)
    dataset_path = write_calibration_dataset(args, data_yaml)
    if rknn_path is not None:
        build_rknn(args, onnx_path, dataset_path, rknn_path)
    write_manifest(args, model_path, data_yaml, onnx_path, dataset_path, rknn_path)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
