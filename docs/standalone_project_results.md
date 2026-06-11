# Standalone Project Results

Date: 2026-06-11

## Summary

已将 seed 整理为独立可运行项目：

- Python 项目入口：`pyproject.toml` + `uv`
- CLI：`uv run tbl ...`
- 标注入口：`uv run tbl annotate`
- 数据校验入口：`uv run tbl validate-dataset`
- 训练入口：`uv run tbl train`
- 评估报告入口：`uv run tbl eval`
- RKNN 导出入口：`uv run tbl export-rknn`
- 交付包导出入口：`uv run tbl package`
- 前端 TypeScript/Bun 检查入口：`bun run check`

## Verification

### Python Environment

Command:

```bash
uv lock
uv sync
```

Result:

- `uv.lock` 已更新为 `tennis-ball-detector-lab v0.1.0`。
- `uv sync` 成功创建 `.venv` 并安装项目依赖。

### Python Tests

Command:

```bash
uv run pytest
```

Result:

```text
10 passed
```

Covered:

- YOLO 标注后端路径安全、视频分组、label 原子写入。
- 新增数据集校验。
- 新增 detector package 导出。

### Frontend TypeScript Check

Command:

```bash
bun install
bun run check
```

Result:

```text
bunx tsc --noEmit
```

TypeScript 检查通过。

### Dataset Validation

Command:

```bash
uv run tbl validate-dataset --allow-missing-images
```

Result:

```text
labels=1897 positives=1212 negatives=685
images=0 missing_images=1897
```

Interpretation:

- seed 仓库包含标签，不包含大体积图片目录。
- 恢复 `yolo/dataset/images/` 后可使用严格模式：

```bash
uv run tbl validate-dataset
```

### Training Dry Run

Command:

```bash
uv run tbl train --data-yaml yolo/dataset_configs/current_plus_low_bitrate_backup/data.yaml --dry-run --name dry_run_check
```

Result:

```text
Using existing data YAML; split preparation was skipped.
Data YAML: yolo/dataset_configs/current_plus_low_bitrate_backup/data.yaml
Model: yolov8n.pt
Dry run only; training was not started.
```

Interpretation:

- 训练入口和参数传递可用。
- 实际训练需要恢复图片数据并在 CUDA 环境运行。

### Evaluation Outputs

Command:

```bash
uv run tbl eval --allow-missing-images
```

Result:

```text
runs/eval/eval_report.md
runs/eval/eval_metrics.json
```

### Detector Package Export

Command:

```bash
uv run tbl package \
  --model-pt yolo/models/yolo/best.pt \
  --model-onnx yolo/runs/rknn_ptq/best_rk3576_1280.onnx \
  --model-rknn yolo/runs/rknn_ptq/best_rk3576_w8a8.rknn \
  --eval-report runs/eval/eval_report.md \
  --eval-metrics runs/eval/eval_metrics.json
```

Result:

```text
detector_package/
  eval_metrics.json
  eval_report.md
  labels.json
  metadata.json
  model.onnx
  model.pt
  model.rknn
  package_manifest.json
  postprocessing.json
  preprocessing.json
```

The generated package includes the full TennisBotCV handoff model set:

- `model.pt`
- `model.onnx`
- `model.rknn`

## Known Data Limitation

This seed checkout intentionally excludes large image folders and generated training outputs. The project is structurally runnable now; full training and image-backed validation require restoring local image data under `yolo/dataset/images/` or rebuilding it from source videos.
