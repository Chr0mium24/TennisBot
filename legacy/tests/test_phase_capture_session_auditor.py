from __future__ import annotations

import json
from pathlib import Path
import shutil

import cv2
import numpy as np

from tennisbotcv.calibration.workflows.phase_session_audit import build_audit_report, missing_files


FRAME_MEANS = [110.0, 140.0, 115.0, 135.0]


def test_session_audit_reads_asset_means_when_manifest_means_are_missing(tmp_path: Path) -> None:
    manifest_path, source_frames = write_manifest(tmp_path / "target", include_means=False)
    session_dir = write_session(tmp_path / "session", source_frames, order=[0, 1, 2, 3])

    report = build_audit_report(
        session_dir=session_dir,
        manifest_path=manifest_path,
        min_views=1,
        min_pairs=1,
        view_glob="view*",
        min_frame_dynamic_range=16.0,
        max_sequence_mean_residual=6.0,
        min_sequence_mean_correlation=0.75,
    )

    assert report["accepted"] is True
    assert report["paired_ready_count"] == 1
    assert report["left"]["views"][0]["sequence_signature"]["correlation"] > 0.99


def test_session_audit_blocks_exact_filenames_with_reversed_frame_content(tmp_path: Path) -> None:
    manifest_path, source_frames = write_manifest(tmp_path / "target", include_means=True)
    session_dir = write_session(tmp_path / "session", source_frames, order=[3, 2, 1, 0])

    report = build_audit_report(
        session_dir=session_dir,
        manifest_path=manifest_path,
        min_views=1,
        min_pairs=1,
        view_glob="view*",
        min_frame_dynamic_range=16.0,
        max_sequence_mean_residual=6.0,
        min_sequence_mean_correlation=0.75,
    )

    assert report["accepted"] is False
    assert report["paired_ready_count"] == 0
    for side in ("left", "right"):
        view = report[side]["views"][0]
        assert view["match_mode"] == "exact_names"
        assert view["status"] == "blocked"
        assert view["sequence_signature"]["correlation"] < 0.0
        assert view["sequence_signature"]["failures"]
    assert any(
        "Check display frame order and capture ordering" in action
        for action in report["recommended_actions"]
    )


def test_session_audit_reports_capture_progress_for_missing_planned_views(tmp_path: Path) -> None:
    manifest_path, source_frames = write_manifest(tmp_path / "target", include_means=True)
    session_dir = write_session(tmp_path / "session", source_frames, order=[0, 1, 2, 3])
    write_capture_plan(session_dir, ["view001", "view002"])

    report = build_audit_report(
        session_dir=session_dir,
        manifest_path=manifest_path,
        min_views=2,
        min_pairs=2,
        view_glob="view*",
        min_frame_dynamic_range=16.0,
        max_sequence_mean_residual=6.0,
        min_sequence_mean_correlation=0.75,
    )

    progress = report["capture_progress"]
    assert report["accepted"] is False
    assert progress["ready_for_batch_build"] is False
    assert progress["remaining_pairs_needed"] == 1
    assert progress["left_missing_planned_views"] == ["view002"]
    assert progress["right_missing_planned_views"] == ["view002"]
    assert progress["next_view_to_fix"]["name"] == "view002"
    assert progress["next_view_to_fix"]["left_status"] == "missing"
    assert progress["next_view_to_fix"]["right_status"] == "missing"
    assert "Capture or fix 1 more paired left/right ready view(s) before batch build." in report[
        "recommended_actions"
    ]
    assert any("Capture both left/view002 and right/view002" in action for action in report["recommended_actions"])


def test_session_audit_recommends_manifest_filenames_for_empty_view_dirs(tmp_path: Path) -> None:
    manifest_path, _source_frames = write_manifest(tmp_path / "target", include_means=True)
    session_dir = tmp_path / "session"
    for side in ("left", "right"):
        (session_dir / side / "view001").mkdir(parents=True)

    report = build_audit_report(
        session_dir=session_dir,
        manifest_path=manifest_path,
        min_views=1,
        min_pairs=1,
        view_glob="view*",
        min_frame_dynamic_range=16.0,
        max_sequence_mean_residual=6.0,
        min_sequence_mean_correlation=0.75,
    )

    expected = [f"phase_{index:02d}.png" for index in range(len(FRAME_MEANS))]
    assert report["accepted"] is False
    for side in ("left", "right"):
        view = report[side]["views"][0]
        assert view["missing_files"] == expected
    actions = "\n".join(report["recommended_actions"])
    assert "left/view001: phase_00.png" in actions
    assert "right/view001: phase_00.png" in actions
    assert "<ordered_frame_" not in actions
    assert "Check display frame order" not in actions


def test_missing_files_uses_manifest_tail_for_incomplete_ordered_capture() -> None:
    expected = [f"phase_{index:02d}.png" for index in range(4)]

    assert missing_files(
        expected_files=expected,
        image_files=["capture_00.png", "capture_01.png"],
        exact_match=False,
        ordered_fallback=False,
    ) == ["phase_02.png", "phase_03.png"]


def write_manifest(target_dir: Path, include_means: bool) -> tuple[Path, list[Path]]:
    frames_dir = target_dir / "frames"
    frames_dir.mkdir(parents=True)
    frame_paths = []
    manifest_frames = []
    for index, mean in enumerate(FRAME_MEANS):
        frame_path = frames_dir / f"phase_{index:02d}.png"
        image = synthetic_phase_frame(mean)
        cv2.imwrite(str(frame_path), image)
        frame_paths.append(frame_path)
        record = {
            "index": index,
            "path": f"frames/{frame_path.name}",
            "min_intensity": int(np.min(image)),
            "max_intensity": int(np.max(image)),
        }
        if include_means:
            record["mean_intensity"] = float(np.mean(image))
        manifest_frames.append(record)
    manifest_path = target_dir / "manifest.json"
    manifest_path.write_text(json.dumps({"frames": manifest_frames}, indent=2) + "\n", encoding="utf-8")
    return manifest_path, frame_paths


def synthetic_phase_frame(mean: float) -> np.ndarray:
    low = int(round(mean - 40.0))
    high = int(round(mean + 40.0))
    yy, xx = np.indices((32, 32))
    checker = ((xx + yy) % 2) == 0
    return np.where(checker, high, low).astype(np.uint8)


def write_session(session_dir: Path, source_frames: list[Path], order: list[int]) -> Path:
    for side in ("left", "right"):
        view_dir = session_dir / side / "view001"
        view_dir.mkdir(parents=True)
        for output_index, source_index in enumerate(order):
            shutil.copy2(source_frames[source_index], view_dir / f"phase_{output_index:02d}.png")
    return session_dir


def write_capture_plan(session_dir: Path, view_names: list[str]) -> None:
    session_dir.mkdir(parents=True, exist_ok=True)
    payload = {"views": [{"name": name} for name in view_names]}
    (session_dir / "capture_plan.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
