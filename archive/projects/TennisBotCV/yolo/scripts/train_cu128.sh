#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
YOLO_ROOT="${ROOT}/yolo"
PY="${YOLO_ROOT}/.venv-yolo-cu128/bin/python"

if [[ ! -x "${PY}" ]]; then
  PY="${YOLO_ROOT}/.venv-yolo-cu128/Scripts/python.exe"
fi

if [[ ! -x "${PY}" ]]; then
  echo "CUDA 12.8 environment not found. Run ./yolo/scripts/setup_cu128_env.sh first." >&2
  exit 1
fi

cd "${ROOT}"
"${PY}" yolo/scripts/train_yolo26n_cam1_700.py "$@"
