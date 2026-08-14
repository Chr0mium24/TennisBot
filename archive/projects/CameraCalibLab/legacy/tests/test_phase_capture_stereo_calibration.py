from __future__ import annotations

import json
from pathlib import Path

from tennisbotcv.calibration.workflows import real_stereo_calibration as stereo


def test_stereo_calibration_reports_insufficient_pair_actions(tmp_path: Path) -> None:
    manifest_path = write_manifest(tmp_path / "target")

    report = stereo.calibrate_stereo_phase_captures(
        manifest_path=manifest_path,
        left_paths=[],
        right_paths=[],
        left_mono_path=None,
        right_mono_path=None,
        min_pairs=2,
        validation_pairs=1,
        cross_validation_folds=2,
        allow_self_test_capture=False,
    )

    assert report["accepted"] is False
    assert report["status"] == "blocked"
    assert report["failed_checks"] == ["valid_pairs_at_least_min"]
    assert any("same-name left/right" in action for action in report["recommended_actions"])


def write_manifest(target_dir: Path) -> Path:
    target_dir.mkdir(parents=True)
    manifest = {
        "target": {"physical_size_from_ppi": {"screen_ppi": 160}},
        "geometry": {"centers_px": [[float(index), float(index)] for index in range(8)]},
    }
    path = target_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path
