from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_capture_passive_gui_dry_run_writes_session(tmp_path: Path) -> None:
    output_dir = tmp_path / "passive_gui_session"

    exit_code = main(
        [
            "capture",
            "passive-gui",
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
    assert manifest["status"] == "ready"
    assert manifest["dry_run"] is True
    assert manifest["frame_count"] == 2
    assert (output_dir / "session.json").exists()


def test_capture_phase_gui_assets_only_writes_assets(tmp_path: Path) -> None:
    config = tmp_path / "phase_capture.yaml"
    output_dir = tmp_path / "phase_gui_assets"
    config.write_text(
        "\n".join(
            [
                "schema_version: 1",
                "capture:",
                "  topology: mono",
                "  target: phase.screen",
                "  detector: phase.multifrequency_decode",
                "  method: phase.mono.reprojection.strict",
                "  camera:",
                "    camera_id: cam1",
                "    width_px: 160",
                "    height_px: 90",
                "    fps: 30",
                "outputs:",
                f"  root: {output_dir}",
                "",
            ]
        ),
        encoding="utf-8",
    )

    exit_code = main(["capture", "phase-gui", "--config", str(config), "--assets-only"])

    assert exit_code == 0
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "ready"
    assert manifest["target"]["target_id"] == "phase.screen"
    assert (output_dir / "display.html").exists()
    assert (output_dir / "frames" / "phase_00.png").exists()
