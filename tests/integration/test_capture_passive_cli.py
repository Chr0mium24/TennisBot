from __future__ import annotations

import json
from pathlib import Path

import cv2

from camera_calib_lab.cli import main


def test_capture_passive_dry_run_writes_session_contract(tmp_path: Path) -> None:
    output_dir = tmp_path / "capture_session"

    exit_code = main(
        [
            "capture",
            "passive",
            "--config",
            "configs/default_checkerboard_capture.yaml",
            "--output",
            str(output_dir),
            "--views",
            "2",
            "--dry-run",
        ]
    )

    assert exit_code == 0
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    session = json.loads((output_dir / "session.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "ready"
    assert manifest["dry_run"] is True
    assert manifest["frame_count"] == 2
    assert manifest["target"]["target_id"] == "checkerboard.board"
    assert session["topology"] == "mono"
    assert session["frames"][0]["frame_role"] == "passive"
    frame_path = output_dir / "cam1" / "view001" / "image.png"
    assert frame_path.exists()
    assert cv2.imread(str(frame_path), cv2.IMREAD_COLOR) is not None
    assert (output_dir / "summary.md").exists()
