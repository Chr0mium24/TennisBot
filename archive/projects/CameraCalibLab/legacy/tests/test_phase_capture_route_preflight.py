from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from tennisbotcv.calibration.workflows.phase_route_preflight import build_preflight_report


STRONG_CORNERS = [
    [[80.0, 80.0], [280.0, 80.0], [280.0, 280.0], [80.0, 280.0]],
    [[520.0, 520.0], [880.0, 520.0], [880.0, 880.0], [520.0, 880.0]],
    [[350.0, 150.0], [650.0, 180.0], [620.0, 480.0], [330.0, 450.0]],
]


def test_preflight_accepts_strong_pose_coverage(tmp_path: Path) -> None:
    manifest_path = write_manifest(tmp_path / "target")
    left_batch = write_batch(tmp_path / "left", manifest_path, STRONG_CORNERS)
    right_batch = write_batch(tmp_path / "right", manifest_path, STRONG_CORNERS)

    report = run_preflight(manifest_path, left_batch, right_batch, allow_weak_coverage=False)

    assert report["accepted"] is True
    assert report["coverage"]["failures"] == []
    assert report["coverage"]["warnings"] == []


def test_preflight_blocks_weak_pose_coverage_by_default(tmp_path: Path) -> None:
    manifest_path = write_manifest(tmp_path / "target")
    weak_corners = [STRONG_CORNERS[0] for _ in STRONG_CORNERS]
    left_batch = write_batch(tmp_path / "left", manifest_path, weak_corners)
    right_batch = write_batch(tmp_path / "right", manifest_path, weak_corners)

    report = run_preflight(manifest_path, left_batch, right_batch, allow_weak_coverage=False)
    relaxed = run_preflight(manifest_path, left_batch, right_batch, allow_weak_coverage=True)

    assert report["accepted"] is False
    assert len(report["coverage"]["failures"]) > 0
    assert report["coverage"]["warnings"] == []
    assert any("Add more varied capture poses" in action for action in report["recommended_actions"])
    assert relaxed["accepted"] is True
    assert relaxed["coverage"]["failures"] == []
    assert len(relaxed["coverage"]["warnings"]) == len(report["coverage"]["failures"])
    assert relaxed["recommended_actions"] == []


def test_preflight_recommends_matching_views_for_unpaired_batches(tmp_path: Path) -> None:
    manifest_path = write_manifest(tmp_path / "target")
    left_batch = write_batch(tmp_path / "left", manifest_path, STRONG_CORNERS)
    right_batch = write_batch(tmp_path / "right", manifest_path, STRONG_CORNERS[:2])

    report = run_preflight(manifest_path, left_batch, right_batch, allow_weak_coverage=True)

    assert report["accepted"] is False
    assert report["pairs"]["unmatched_left_ready_views"] == ["view003"]
    assert any("same-name left/right views" in action for action in report["recommended_actions"])
    assert "Capture or fix matching right-side views for: view003." in report["recommended_actions"]


def test_preflight_recommends_corner_order_fix(tmp_path: Path) -> None:
    manifest_path = write_manifest(tmp_path / "target")
    bad_order = [[[80.0, 80.0], [80.0, 280.0], [280.0, 280.0], [280.0, 80.0]]]
    left_batch = write_batch(tmp_path / "left", manifest_path, bad_order)
    right_batch = write_batch(tmp_path / "right", manifest_path, STRONG_CORNERS[:1])

    report = build_preflight_report(
        manifest_path=manifest_path,
        left_batch_path=left_batch,
        right_batch_path=right_batch,
        min_views=1,
        min_pairs=1,
        min_corner_area_px=100.0,
        min_center_span_x=0.0,
        min_center_span_y=0.0,
        min_area_range_ratio=1.0,
        allow_weak_coverage=True,
    )

    assert report["accepted"] is False
    assert any("Reorder left/view001 image_corners" in action for action in report["recommended_actions"])


def test_preflight_warns_when_view_misses_planned_target(tmp_path: Path) -> None:
    manifest_path = write_manifest(tmp_path / "target")
    metadata = {
        "target_center_norm": [0.80, 0.80],
        "target_area_fraction": 0.30,
        "target_tolerance": {"center_norm": 0.02, "area_fraction": 0.02},
    }
    left_batch = write_batch(tmp_path / "left", manifest_path, STRONG_CORNERS[:1], metadata_by_view={"view001": metadata})
    right_batch = write_batch(tmp_path / "right", manifest_path, STRONG_CORNERS[:1], metadata_by_view={"view001": metadata})

    report = build_preflight_report(
        manifest_path=manifest_path,
        left_batch_path=left_batch,
        right_batch_path=right_batch,
        min_views=1,
        min_pairs=1,
        min_corner_area_px=100.0,
        min_center_span_x=0.0,
        min_center_span_y=0.0,
        min_area_range_ratio=1.0,
        allow_weak_coverage=True,
    )

    assert report["accepted"] is True
    assert report["left"]["views"][0]["planned_target"]["center_error_norm"] > 0.02
    assert report["left"]["views"][0]["planned_target"]["area_error_fraction"] > 0.02
    assert any(item["check"] == "planned_target" for item in report["warnings"])


def run_preflight(
    manifest_path: Path,
    left_batch: Path,
    right_batch: Path,
    allow_weak_coverage: bool,
) -> dict:
    return build_preflight_report(
        manifest_path=manifest_path,
        left_batch_path=left_batch,
        right_batch_path=right_batch,
        min_views=3,
        min_pairs=3,
        min_corner_area_px=100.0,
        min_center_span_x=0.12,
        min_center_span_y=0.10,
        min_area_range_ratio=1.15,
        allow_weak_coverage=allow_weak_coverage,
    )


def write_manifest(target_dir: Path) -> Path:
    target_dir.mkdir(parents=True)
    manifest = {
        "target": {
            "active_pattern": "circular",
            "phase_steps": 1,
        },
        "frames": [{"index": 0, "path": "frames/phase_00.png"}],
    }
    path = target_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path


def write_batch(
    root: Path,
    manifest_path: Path,
    corners_by_view: list[list[list[float]]],
    metadata_by_view: dict[str, dict] | None = None,
) -> Path:
    root.mkdir(parents=True)
    views = []
    for index, corners in enumerate(corners_by_view, start=1):
        view_name = f"view{index:03d}"
        view_dir = root / view_name
        view_dir.mkdir()
        cv2.imwrite(str(view_dir / "phase_00.png"), synthetic_frame())
        view = {
            "name": view_name,
            "frames_dir": str(view_dir),
            "image_corners": corners,
        }
        view.update((metadata_by_view or {}).get(view_name, {}))
        views.append(view)
    batch_path = root / "phase_capture_batch.json"
    batch_path.write_text(
        json.dumps({"target_manifest": str(manifest_path), "views": views}, indent=2) + "\n",
        encoding="utf-8",
    )
    return batch_path


def synthetic_frame() -> np.ndarray:
    yy, xx = np.indices((1000, 1000))
    return np.where(((xx + yy) % 2) == 0, 180, 80).astype(np.uint8)
