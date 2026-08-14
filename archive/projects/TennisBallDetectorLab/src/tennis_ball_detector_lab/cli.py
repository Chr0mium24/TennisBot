from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from .dataset import validate_dataset, write_dataset_report
from .deliverable import export_detector_package
from .evaluate import write_eval_outputs
from .paths import dataset_root, repo_root


def run_python_script(script: Path, extra_args: list[str]) -> int:
    command = [sys.executable, str(script), *extra_args]
    return subprocess.call(command, cwd=repo_root())


def cmd_annotate(args: argparse.Namespace) -> int:
    script = repo_root() / "yolo" / "scripts" / "serve_annotator.py"
    extra = [
        "--images",
        str(args.images_root),
        "--labels",
        str(args.labels_root),
        "--host",
        args.host,
        "--port",
        str(args.port),
    ]
    return run_python_script(script, extra)


def cmd_dataset_validate(args: argparse.Namespace) -> int:
    report = validate_dataset(args.dataset_root, require_images=not args.allow_missing_images)
    write_dataset_report(report, args.output)
    print(f"labels={report.labels} positives={report.positives} negatives={report.negatives}")
    print(f"images={report.images} missing_images={report.missing_images}")
    print(f"report={args.output}")
    if not report.valid:
        for issue in report.issues[:10]:
            print(f"{issue.path}: {issue.message}", file=sys.stderr)
        if len(report.issues) > 10:
            print(f"... {len(report.issues) - 10} more issues", file=sys.stderr)
        return 1
    return 0


def cmd_build_dataset(args: argparse.Namespace) -> int:
    script = repo_root() / "yolo" / "scripts" / "build_current_backup_dataset.py"
    extra = []
    if args.camera:
        extra += ["--camera", args.camera]
    if args.output_dir:
        extra += ["--output-dir", str(args.output_dir)]
    if args.positive_only:
        extra.append("--positive-only")
    if args.dry_run:
        extra.append("--dry-run")
    return run_python_script(script, extra)


def cmd_train(args: argparse.Namespace) -> int:
    script = repo_root() / "yolo" / "scripts" / "train_yolo26n_cam1_700.py"
    extra = []
    if args.data_yaml:
        extra += ["--data-yaml", str(args.data_yaml)]
    else:
        extra += ["--camera", args.camera, "--limit", str(args.limit)]
    extra += [
        "--model",
        args.model,
        "--epochs",
        str(args.epochs),
        "--imgsz",
        str(args.imgsz),
        "--batch",
        args.batch,
        "--device",
        args.device,
        "--name",
        args.name,
    ]
    if args.allow_fewer:
        extra.append("--allow-fewer")
    if args.positive_only:
        extra.append("--positive-only")
    if args.dry_run:
        extra.append("--dry-run")
    return run_python_script(script, extra)


def cmd_eval(args: argparse.Namespace) -> int:
    report = write_eval_outputs(args.dataset_root, args.output_dir, require_images=not args.allow_missing_images)
    print(f"eval_report={args.output_dir / 'eval_report.md'}")
    print(f"eval_metrics={args.output_dir / 'eval_metrics.json'}")
    return 0 if report.valid else 1


def cmd_export_rknn(args: argparse.Namespace) -> int:
    script = repo_root() / "yolo" / "scripts" / "export_yolov8n_rknn_ptq.py"
    extra = [
        "--model",
        str(args.model),
        "--data-yaml",
        str(args.data_yaml),
        "--output-dir",
        str(args.output_dir),
        "--target-platform",
        args.target_platform,
        "--imgsz",
        str(args.imgsz),
        "--calibration-count",
        str(args.calibration_count),
    ]
    if args.skip_rknn:
        extra.append("--skip-rknn")
    if args.force:
        extra.append("--force")
    return run_python_script(script, extra)


def cmd_package(args: argparse.Namespace) -> int:
    output = export_detector_package(
        args.output_dir,
        dataset_root=args.dataset_root,
        model_pt=args.model_pt,
        model_onnx=args.model_onnx,
        model_rknn=args.model_rknn,
        eval_report=args.eval_report,
        eval_metrics=args.eval_metrics,
        package_name=args.name,
    )
    print(f"detector_package={output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tbl", description="Tennis Ball Detector Lab command line tools.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    annotate = subparsers.add_parser("annotate", help="Serve the local YOLO annotator.")
    annotate.add_argument("--images-root", type=Path, default=dataset_root() / "images")
    annotate.add_argument("--labels-root", type=Path, default=dataset_root() / "labels")
    annotate.add_argument("--host", default="127.0.0.1")
    annotate.add_argument("--port", type=int, default=8765)
    annotate.set_defaults(func=cmd_annotate)

    validate = subparsers.add_parser("validate-dataset", help="Validate YOLO labels and image pairing.")
    validate.add_argument("--dataset-root", type=Path, default=dataset_root())
    validate.add_argument("--output", type=Path, default=repo_root() / "runs" / "dataset_validation.json")
    validate.add_argument("--allow-missing-images", action="store_true")
    validate.set_defaults(func=cmd_dataset_validate)

    build_dataset = subparsers.add_parser("build-dataset", help="Build train/val manifests.")
    build_dataset.add_argument("--camera", choices=("all", "cam1", "cam2"), default="all")
    build_dataset.add_argument("--output-dir", type=Path)
    build_dataset.add_argument("--positive-only", action="store_true")
    build_dataset.add_argument("--dry-run", action="store_true")
    build_dataset.set_defaults(func=cmd_build_dataset)

    train = subparsers.add_parser("train", help="Train or dry-run a YOLO model.")
    train.add_argument("--data-yaml", type=Path)
    train.add_argument("--camera", choices=("cam1", "cam2"), default="cam1")
    train.add_argument("--limit", type=int, default=700)
    train.add_argument("--model", default="yolov8n.pt")
    train.add_argument("--epochs", type=int, default=120)
    train.add_argument("--imgsz", type=int, default=1280)
    train.add_argument("--batch", default="auto")
    train.add_argument("--device", default="0")
    train.add_argument("--name", default="tennis_ball_yolov8n")
    train.add_argument("--allow-fewer", action="store_true")
    train.add_argument("--positive-only", action="store_true")
    train.add_argument("--dry-run", action="store_true")
    train.set_defaults(func=cmd_train)

    eval_parser = subparsers.add_parser("eval", help="Write dataset/evaluation report files.")
    eval_parser.add_argument("--dataset-root", type=Path, default=dataset_root())
    eval_parser.add_argument("--output-dir", type=Path, default=repo_root() / "runs" / "eval")
    eval_parser.add_argument("--allow-missing-images", action="store_true")
    eval_parser.set_defaults(func=cmd_eval)

    export_rknn = subparsers.add_parser("export-rknn", help="Export YOLO model to ONNX/RKNN.")
    export_rknn.add_argument("--model", type=Path, required=True)
    export_rknn.add_argument(
        "--data-yaml",
        type=Path,
        default=repo_root() / "yolo" / "dataset_configs" / "current_plus_low_bitrate_backup" / "data.yaml",
    )
    export_rknn.add_argument("--output-dir", type=Path, default=repo_root() / "yolo" / "runs" / "rknn_ptq")
    export_rknn.add_argument("--target-platform", default="rk3576")
    export_rknn.add_argument("--imgsz", type=int, default=1280)
    export_rknn.add_argument("--calibration-count", type=int, default=200)
    export_rknn.add_argument("--skip-rknn", action="store_true")
    export_rknn.add_argument("--force", action="store_true")
    export_rknn.set_defaults(func=cmd_export_rknn)

    package = subparsers.add_parser("package", help="Export the TennisBotCV detector handoff package.")
    package.add_argument("--output-dir", type=Path, default=repo_root() / "detector_package")
    package.add_argument("--dataset-root", type=Path, default=dataset_root())
    package.add_argument("--model-pt", type=Path)
    package.add_argument("--model-onnx", type=Path)
    package.add_argument("--model-rknn", type=Path)
    package.add_argument("--eval-report", type=Path)
    package.add_argument("--eval-metrics", type=Path)
    package.add_argument("--name", default="tennis_ball_detector")
    package.set_defaults(func=cmd_package)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
