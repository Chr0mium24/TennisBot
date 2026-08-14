from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


MODULE_PATH = Path(__file__).resolve().parents[1] / "yolo" / "scripts" / "serve_annotator.py"


def load_backend_module():
    spec = importlib.util.spec_from_file_location("serve_annotator", MODULE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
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


def test_parse_image_path_extracts_video_camera_and_frame() -> None:
    backend = load_backend_module()

    record = backend.parse_image_path("cam1/session_20260515_094552_cam1_frame_000012.jpg")

    assert record.video == "session_20260515_094552"
    assert record.camera == "cam1"
    assert record.frame == 12


def test_build_video_summaries_counts_camera_progress(tmp_path: Path) -> None:
    backend = load_backend_module()
    images_root = tmp_path / "images"
    labels_root = tmp_path / "labels"
    image_paths = [
        "cam1/session_a_cam1_frame_000000.jpg",
        "cam1/session_a_cam1_frame_000001.jpg",
        "cam2/session_a_cam2_frame_000000.jpg",
        "cam1/session_b_cam1_frame_000000.jpg",
    ]
    for image_path in image_paths:
        path = images_root / image_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"image")
    label_texts = {
        "cam1/session_a_cam1_frame_000000.txt": "",
        "cam2/session_a_cam2_frame_000000.txt": "0 0.5 0.5 0.1 0.1\n",
    }
    for label_path, label_text in label_texts.items():
        path = labels_root / label_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(label_text, encoding="utf-8")

    summaries = backend.build_video_summaries(images_root, labels_root)

    session_a = next(video for video in summaries if video["id"] == "session_a")
    assert session_a["total"] == 3
    assert session_a["labeled"] == 2
    assert session_a["unlabeled"] == 1
    assert session_a["empty"] == 1
    assert session_a["ball"] == 1
    assert session_a["cameras"]["cam1"]["total"] == 2
    assert session_a["cameras"]["cam1"]["labeled"] == 1
    assert session_a["cameras"]["cam1"]["unlabeled"] == 1
    assert session_a["cameras"]["cam1"]["empty"] == 1
    assert session_a["cameras"]["cam1"]["ball"] == 0
    assert session_a["cameras"]["cam2"]["total"] == 1
    assert session_a["cameras"]["cam2"]["labeled"] == 1
    assert session_a["cameras"]["cam2"]["unlabeled"] == 0
    assert session_a["cameras"]["cam2"]["empty"] == 0
    assert session_a["cameras"]["cam2"]["ball"] == 1


def test_build_video_summaries_counts_excluded_samples(tmp_path: Path) -> None:
    backend = load_backend_module()
    images_root = tmp_path / "images"
    labels_root = tmp_path / "labels"
    excluded_file = tmp_path / "excluded_images.txt"
    for image_path in [
        "cam1/session_a_cam1_frame_000000.jpg",
        "cam1/session_a_cam1_frame_000001.jpg",
    ]:
        path = images_root / image_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"image")
    excluded_file.write_text("cam1/session_a_cam1_frame_000001.jpg\n", encoding="utf-8")

    summaries = backend.build_video_summaries(images_root, labels_root, excluded_file)

    session_a = next(video for video in summaries if video["id"] == "session_a")
    assert session_a["excluded"] == 1
    assert session_a["cameras"]["cam1"]["excluded"] == 1


def test_excluded_file_roundtrip(tmp_path: Path) -> None:
    backend = load_backend_module()
    excluded_file = tmp_path / "excluded_images.txt"

    backend.write_excluded_paths(excluded_file, {"cam1/session_a_cam1_frame_000001.jpg"})

    assert excluded_file.read_text(encoding="utf-8") == "cam1/session_a_cam1_frame_000001.jpg\n"
    assert backend.read_excluded_paths(excluded_file) == {"cam1/session_a_cam1_frame_000001.jpg"}

    backend.write_excluded_paths(excluded_file, set())

    assert excluded_file.read_text(encoding="utf-8") == ""


def test_atomic_write_text_replaces_existing_file(tmp_path: Path) -> None:
    backend = load_backend_module()
    label_path = tmp_path / "labels" / "cam1" / "frame_000001.txt"

    assert backend.atomic_write_text(label_path, "0 0.5 0.5 0.1 0.1\n") > 0
    assert label_path.read_text(encoding="utf-8") == "0 0.5 0.5 0.1 0.1\n"

    assert backend.atomic_write_text(label_path, "") == 0
    assert label_path.read_text(encoding="utf-8") == ""
    assert not list(label_path.parent.glob("*.tmp"))
