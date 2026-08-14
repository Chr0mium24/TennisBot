from __future__ import annotations

import json
from pathlib import Path

from tennis_ball_detector_lab.dataset import validate_dataset
from tennis_ball_detector_lab.deliverable import export_detector_package


def make_sample(dataset_root: Path, camera: str = "cam1", stem: str = "sample_cam1_frame_000001") -> None:
    image = dataset_root / "images" / camera / f"{stem}.jpg"
    label = dataset_root / "labels" / camera / f"{stem}.txt"
    image.parent.mkdir(parents=True, exist_ok=True)
    label.parent.mkdir(parents=True, exist_ok=True)
    image.write_bytes(b"fake image")
    label.write_text("0 0.5 0.5 0.1 0.1\n", encoding="utf-8")


def test_validate_dataset_counts_labels_and_images(tmp_path: Path) -> None:
    dataset_root = tmp_path / "dataset"
    make_sample(dataset_root)
    empty = dataset_root / "labels" / "cam1" / "empty_cam1_frame_000002.txt"
    empty.write_text("", encoding="utf-8")

    report = validate_dataset(dataset_root, require_images=False)

    assert report.valid
    assert report.labels == 2
    assert report.positives == 1
    assert report.negatives == 1
    assert report.images == 1
    assert report.missing_images == 1
    assert report.cameras == {"cam1": 2}


def test_validate_dataset_can_require_images(tmp_path: Path) -> None:
    dataset_root = tmp_path / "dataset"
    label = dataset_root / "labels" / "cam1" / "missing_cam1_frame_000001.txt"
    label.parent.mkdir(parents=True, exist_ok=True)
    label.write_text("0 0.5 0.5 0.1 0.1\n", encoding="utf-8")

    report = validate_dataset(dataset_root, require_images=True)

    assert not report.valid
    assert report.missing_images == 1
    assert report.issues[0].message == "missing matching image"


def test_export_detector_package_writes_handoff_contract(tmp_path: Path) -> None:
    dataset_root = tmp_path / "dataset"
    make_sample(dataset_root)
    model = tmp_path / "best.pt"
    model.write_bytes(b"model")

    output = export_detector_package(
        tmp_path / "detector_package",
        dataset_root=dataset_root,
        model_pt=model,
    )

    expected = {
        "metadata.json",
        "labels.json",
        "preprocessing.json",
        "postprocessing.json",
        "model.pt",
        "eval_report.md",
        "eval_metrics.json",
        "package_manifest.json",
    }
    assert expected.issubset({path.name for path in output.iterdir()})
    metadata = json.loads((output / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["models"]["pt"]["path"] == "model.pt"
    assert metadata["dataset_summary"]["labels"] == 1
