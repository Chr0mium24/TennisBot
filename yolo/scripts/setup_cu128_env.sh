#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
YOLO_ROOT="${ROOT}/yolo"
VENV="${YOLO_ROOT}/.venv-yolo-cu128"

cd "${ROOT}"

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is not installed. Install it first: https://docs.astral.sh/uv/getting-started/installation/" >&2
  exit 1
fi

uv venv --python 3.12 "${VENV}"

PY="${VENV}/bin/python"
if [[ ! -x "${PY}" ]]; then
  PY="${VENV}/Scripts/python.exe"
fi

uv pip install --python "${PY}" torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128
uv pip install --python "${PY}" "ultralytics>=8.4.46" "opencv-python>=4.13.0.92" "pyyaml>=6.0.0"

"${PY}" - <<'PY'
import torch
print("torch:", torch.__version__)
print("torch cuda:", torch.version.cuda)
print("cuda available:", torch.cuda.is_available())
if torch.cuda.is_available():
    print("device:", torch.cuda.get_device_name(0))
PY

echo
echo "Run training with:"
echo "  yolo/.venv-yolo-cu128/bin/python yolo/scripts/train_yolo26n_cam1_700.py --allow-fewer"
