#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
uv run python yolo/train_yolo26n_cam1_700.py "$@"
