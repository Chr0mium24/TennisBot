from __future__ import annotations

from pathlib import Path


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def yolo_root() -> Path:
    return repo_root() / "yolo"


def dataset_root() -> Path:
    return yolo_root() / "dataset"
