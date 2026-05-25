from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


MODULE_PATH = Path(__file__).resolve().parents[1] / "yolo" / "scripts" / "serve_annotator.py"


def load_backend_module():
    spec = importlib.util.spec_from_file_location("serve_annotator", MODULE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_safe_relative_path_stays_under_root(tmp_path: Path) -> None:
    backend = load_backend_module()

    resolved = backend.safe_relative_path(tmp_path, "cam1/frame_000001.jpg", {".jpg"})

    assert resolved == tmp_path.resolve() / "cam1" / "frame_000001.jpg"


def test_safe_relative_path_rejects_unsafe_paths(tmp_path: Path) -> None:
    backend = load_backend_module()

    for raw_path in ("../escape.jpg", "/absolute.jpg", "cam1/../../escape.jpg", "cam1/frame.txt"):
        with pytest.raises(ValueError):
            backend.safe_relative_path(tmp_path, raw_path, {".jpg"})


def test_atomic_write_text_replaces_existing_file(tmp_path: Path) -> None:
    backend = load_backend_module()
    label_path = tmp_path / "labels" / "cam1" / "frame_000001.txt"

    assert backend.atomic_write_text(label_path, "0 0.5 0.5 0.1 0.1\n") > 0
    assert label_path.read_text(encoding="utf-8") == "0 0.5 0.5 0.1 0.1\n"

    assert backend.atomic_write_text(label_path, "") == 0
    assert label_path.read_text(encoding="utf-8") == ""
    assert not list(label_path.parent.glob("*.tmp"))
