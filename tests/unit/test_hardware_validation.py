from __future__ import annotations

from pathlib import Path

from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.diagnostics.hardware_validation import validate_hardware_artifacts


def test_hardware_validation_accepts_real_like_artifacts(tmp_path: Path) -> None:
    capture_dir = tmp_path / "capture"
    calibration_dir = tmp_path / "calibration"
    comparison_dir = tmp_path / "comparison"
    capture_dir.mkdir()
    calibration_dir.mkdir()
    comparison_dir.mkdir()
    write_json(
        capture_dir / "manifest.json",
        {"status": "ready", "dry_run": False, "frame_count": 12},
    )
    write_json(
        capture_dir / "session.json",
        {"source": "real", "frames": [{"view_id": f"view{index:03d}"} for index in range(12)]},
    )
    write_json(calibration_dir / "manifest.json", {"status": "ready"})
    write_json(calibration_dir / "calibration.json", {"status": "ready", "metrics": {"validation_rms_px": 0.42}})
    write_json(comparison_dir / "manifest.json", {"status": "ready"})
    write_json(
        comparison_dir / "result.json",
        {
            "status": "ready",
            "dataset": {"source": "real", "session": str(capture_dir)},
            "rankings": [{"rank": 1, "method": "checkerboard.mono.opencv", "score": 0.42}],
        },
    )
    (comparison_dir / "review.html").write_text("<!doctype html>\n", encoding="utf-8")
    write_json(comparison_dir / "prediction.json", {"status": "ready"})

    result = validate_hardware_artifacts(capture_dir, calibration_dir, comparison_dir)

    assert result["accepted"] is True
    assert result["issue_count"] == 0


def test_hardware_validation_rejects_dry_run_capture(tmp_path: Path) -> None:
    capture_dir = tmp_path / "capture"
    capture_dir.mkdir()
    write_json(capture_dir / "manifest.json", {"status": "ready", "dry_run": True, "frame_count": 12})
    write_json(capture_dir / "session.json", {"source": "synthetic", "frames": []})

    result = validate_hardware_artifacts(capture_dir)

    assert result["accepted"] is False
    assert any(check["name"] == "capture is not dry-run" and not check["accepted"] for check in result["checks"])
