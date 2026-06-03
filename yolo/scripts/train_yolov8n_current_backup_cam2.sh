#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

cd "${ROOT}"
uv run python yolo/scripts/train_yolo26n_cam1_700.py \
  --data-yaml yolo/dataset_configs/current_plus_low_bitrate_backup_cam2/data.yaml \
  --model yolov8n.pt \
  --name yolov8n_current_plus_low_bitrate_backup_cam2 \
  "$@"
