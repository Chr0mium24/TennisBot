from __future__ import annotations

import json
from pathlib import Path

from tennisbotcv.calibration.workflows import phase_capture_sequence as validator


def test_recommendations_explain_common_capture_gate_failures() -> None:
    failed = [
        "frame_count_match",
        "rectification_available",
        "phase_contrast_ratio_within_limit",
        "decode_p95_within_limit",
    ]

    actions = validator.recommendations_for_failed_checks(failed)

    assert len(actions) == len(failed)
    assert any("manifest phase-frame count" in action for action in actions)
    assert any("image_corners" in action for action in actions)
    assert any("focus" in action for action in actions)
    assert any("high-tail decode errors" in action for action in actions)


def test_validate_capture_sequence_reports_failed_checks_and_actions(tmp_path: Path) -> None:
    manifest_path = write_minimal_manifest(tmp_path / "target")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    report, rectified = validator.validate_capture_sequence(
        manifest_path=manifest_path,
        manifest=manifest,
        capture_glob="",
        frames_dir=tmp_path / "empty_capture",
        image_corners_arg="",
        patch_size_px=16,
        max_decode_rms_px=0.10,
        max_decode_p95_px=0.20,
        max_clip_fraction=0.02,
        max_mean_residual_gray=6.0,
        min_phase_contrast_ratio=0.45,
        min_phase_axis_balance=0.92,
    )

    assert rectified == []
    assert report["accepted"] is False
    assert report["status"] == "blocked"
    assert report["failed_gate_checks"] == [
        name for name, passed in report["gate_checks"].items() if not passed
    ]
    assert "frame_count_match" in report["failed_gate_checks"]
    assert "rectification_available" in report["failed_gate_checks"]
    assert "decode_has_no_failures" in report["failed_gate_checks"]
    assert report["recommended_actions"]


def write_minimal_manifest(target_dir: Path) -> Path:
    target_dir.mkdir(parents=True)
    manifest = {
        "target": {
            "active_pattern": "fringe_xy",
            "phase_steps": 4,
            "texture_width_px": 64,
            "texture_height_px": 64,
            "ring_pitch_px": 12,
        },
        "geometry": {
            "centers_px": [[32.0, 32.0]],
            "corners_px": [[0.0, 0.0], [63.0, 0.0], [63.0, 63.0], [0.0, 63.0]],
        },
        "frames": [
            {
                "index": index,
                "path": f"frames/phase_{index:02d}.png",
                "mean_intensity": 128.0,
            }
            for index in range(8)
        ],
    }
    path = target_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path
