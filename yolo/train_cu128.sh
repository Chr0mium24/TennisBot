#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${ROOT}/.venv-yolo-cu128/bin/python"

if [[ ! -x "${PY}" ]]; then
  PY="${ROOT}/.venv-yolo-cu128/Scripts/python.exe"
fi

if [[ ! -x "${PY}" ]]; then
  echo "CUDA 12.8 environment not found. Run ./yolo/setup_cu128_env.sh first." >&2
  exit 1
fi

cd "${ROOT}"
"${PY}" yolo/train_yolo26n_cam1_700.py "$@"
