# TennisBallDetectorLab

> [!NOTE]
> This repository is archived and no longer maintained. Its final snapshot is
> preserved in the public [TennisBot archive](https://github.com/Chr0mium24/TennisBot),
> together with an April–August 2026 project history.

Standalone workspace for tennis-ball YOLO annotation, training, evaluation, RKNN export, and detector-package handoff.

The project was split from TennisBotCV so TennisBotCV can consume a detector package at runtime instead of owning the annotation and training workflow.

## What This Project Does

```text
frames/images -> YOLO labels -> train/validate detector -> export pt/onnx/rknn -> detector_package/
```

The handoff package contract is:

```text
detector_package/
  metadata.json
  labels.json
  preprocessing.json
  postprocessing.json
  model.pt
  model.onnx
  model.rknn
  eval_report.md
  eval_metrics.json
```

`model.pt`, `model.onnx`, and `model.rknn` are included when supplied to the export command.

## Requirements

- Python 3.12+
- `uv` for Python commands
- `bun` for frontend TypeScript checks
- CUDA machine for full YOLO training
- RKNN-Toolkit2 environment for RK3576 `.rknn` conversion

## Layout

```text
src/tennis_ball_detector_lab/  CLI, dataset validation, evaluation, package export
yolo/                         YOLO labels, configs, scripts, RKNN/export workspace
web/yolo-annotator/           local annotation frontend served by FastAPI backend
tests/                        Python tests
docs/                         plans, architecture notes, experiment results
model_packages/               optional exported package history, ignored by git
detector_package/             default handoff output, ignored by git
```

Large local data is intentionally ignored:

- `yolo/dataset/images/`
- `yolo/dataset_backup_*/`
- `yolo/runs/training/`
- `yolo/models/`
- `detector_package/`

## Setup

```bash
uv sync
uv run pytest
bun install
bun run check
```

## Annotation

Start the reliable local annotator backend:

```bash
uv run tbl annotate
```

Open:

```text
http://127.0.0.1:8765
```

Defaults:

- Images: `yolo/dataset/images`
- Labels: `yolo/dataset/labels`
- Excluded list: `yolo/dataset/excluded_images.txt`

The static fallback remains available at `web/yolo-annotator/index.html`, but backend mode is preferred because it writes labels atomically.

## Dataset Validation

Validate labels and require matching images:

```bash
uv run tbl validate-dataset
```

Validate this checkout without copied images:

```bash
uv run tbl validate-dataset --allow-missing-images
```

The JSON report is written to `runs/dataset_validation.json`.

## Build Train/Val Manifests

Build the current-plus-backup dataset:

```bash
uv run tbl build-dataset
```

Build per-camera manifests:

```bash
uv run tbl build-dataset --camera cam1
uv run tbl build-dataset --camera cam2
```

This repository does not include large image folders, so manifest generation needs local images restored first.

## Train

Dry-run the training command:

```bash
uv run tbl train --data-yaml yolo/dataset_configs/current_plus_low_bitrate_backup/data.yaml --dry-run
```

Train on CUDA:

```bash
uv run tbl train \
  --data-yaml yolo/dataset_configs/current_plus_low_bitrate_backup/data.yaml \
  --model yolov8n.pt \
  --device 0 \
  --name tennis_ball_yolov8n
```

The existing shell scripts are still available under `yolo/scripts/`.

## Evaluation Report

Write a dataset/evaluation report:

```bash
uv run tbl eval --allow-missing-images
```

Outputs:

```text
runs/eval/eval_report.md
runs/eval/eval_metrics.json
```

When full images and a trained model are available, extend this report with model metrics from the training run before packaging.

## RK3576 Export

Export ONNX only:

```bash
uv run tbl export-rknn \
  --model yolo/runs/training/tennis_ball_yolov8n/weights/best.pt \
  --skip-rknn
```

Export ONNX and RKNN in an RKNN-Toolkit2 environment:

```bash
uv run --with rknn-toolkit2 --with torchvision==0.19.0 --with onnx==1.17.0 \
  tbl export-rknn \
  --model yolo/runs/training/tennis_ball_yolov8n/weights/best.pt \
  --target-platform rk3576 \
  --calibration-count 200
```

Outputs default to `yolo/runs/rknn_ptq/`.

## Export Handoff Package

Package available artifacts:

```bash
uv run tbl package \
  --model-pt yolo/runs/training/tennis_ball_yolov8n/weights/best.pt \
  --model-onnx yolo/runs/rknn_ptq/best_rk3576_1280.onnx \
  --model-rknn yolo/runs/rknn_ptq/best_rk3576_w8a8.rknn \
  --eval-report runs/eval/eval_report.md \
  --eval-metrics runs/eval/eval_metrics.json
```

For this checkout, you can package the included ONNX/RKNN artifacts without a `.pt` model:

```bash
uv run tbl eval --allow-missing-images
uv run tbl package \
  --model-onnx yolo/runs/rknn_ptq/best_rk3576_1280.onnx \
  --model-rknn yolo/runs/rknn_ptq/best_rk3576_w8a8.rknn \
  --eval-report runs/eval/eval_report.md \
  --eval-metrics runs/eval/eval_metrics.json
```

The default output directory is `detector_package/`.
