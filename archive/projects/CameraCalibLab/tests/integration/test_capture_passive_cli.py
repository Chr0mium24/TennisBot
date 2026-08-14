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
    assert manifest["camera"]["width_px"] == 3840
    assert manifest["camera"]["height_px"] == 2160
    assert session["topology"] == "mono"
    assert session["frames"][0]["frame_role"] == "passive"
    frame_path = output_dir / "cam1" / "view001" / "image.png"
    assert frame_path.exists()
    assert cv2.imread(str(frame_path), cv2.IMREAD_COLOR) is not None
    assert (output_dir / "summary.md").exists()

    audit_output = output_dir / "audit.json"
    assert main(["capture", "audit", "--session", str(output_dir), "--output", str(audit_output)]) == 0
    audit = json.loads(audit_output.read_text(encoding="utf-8"))
    assert audit["status"] == "ready"
    assert audit["missing_frame_count"] == 0
    assert audit["frames"][0]["frames"][0]["image_size"] == [3840, 2160]

    observations_output = output_dir / "observations.json"
    assert main(["capture", "detect", "--session", str(output_dir), "--output", str(observations_output)]) == 0
    observations = json.loads(observations_output.read_text(encoding="utf-8"))
    assert observations["target_type"] == "checkerboard"
    assert observations["views"][0]["accepted"] is True
    assert len(observations["views"][0]["image_points"]) == 54

    top_level_observations_output = output_dir / "top_level_observations.json"
    assert (
        main(
            [
                "detect",
                "run",
                "--session",
                str(output_dir),
                "--method",
                "checkerboard.mono.opencv",
                "--output",
                str(top_level_observations_output),
            ]
        )
        == 0
    )
    top_level_observations = json.loads(top_level_observations_output.read_text(encoding="utf-8"))
    assert top_level_observations["observation_id"].endswith("checkerboard.opencv")
    assert top_level_observations["views"][0]["accepted"] is True
