from __future__ import annotations

import json
from pathlib import Path

from tennisbotcv.calibration.workflows import real_mono_calibration as mono


def test_real_mono_calibration_reports_insufficient_view_actions(tmp_path: Path) -> None:
    manifest_path = write_manifest(tmp_path / "target")

    report = mono.calibrate_real_phase_captures(
        manifest_path=manifest_path,
        capture_paths=[],
        min_views=2,
        validation_views=1,
        cross_validation_folds=2,
        allow_self_test_capture=False,
    )

    assert report["accepted"] is False
    assert report["status"] == "blocked"
    assert report["failed_checks"] == ["valid_views_at_least_min"]
    assert any("Add more accepted real phase-capture views" in action for action in report["recommended_actions"])


def write_manifest(target_dir: Path) -> Path:
    target_dir.mkdir(parents=True)
    manifest = {
        "target": {"physical_size_from_ppi": {"screen_ppi": 160}},
        "geometry": {"centers_px": [[float(index), float(index)] for index in range(8)]},
    }
    path = target_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path
