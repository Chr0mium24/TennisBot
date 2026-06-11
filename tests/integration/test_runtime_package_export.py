from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_runtime_package_export_and_verify_from_synthetic_stereo(tmp_path: Path) -> None:
    run_dir = tmp_path / "synthetic_stereo_smoke"
    package_dir = tmp_path / "package"
    verify_dir = tmp_path / "verify"

    assert main(
        [
            "experiment",
            "run",
            "--config",
            "experiments/definitions/synthetic_stereo_smoke.yaml",
            "--output",
            str(run_dir),
        ]
    ) == 0
    assert main(["package", "export", "--run", str(run_dir), "--output", str(package_dir)]) == 0
    assert main(["package", "verify", "--package-dir", str(package_dir), "--output", str(verify_dir)]) == 0

    package = json.loads((package_dir / "package.json").read_text(encoding="utf-8"))
    verification = json.loads((verify_dir / "verification.json").read_text(encoding="utf-8"))
    assert package["status"] == "ready"
    assert package["topology"] == "stereo"
    assert package["method_id"] == "charuco.stereo.opencv"
    assert (package_dir / "calibration.json").exists()
    assert (package_dir / "calibration_opencv.yaml").exists()
    assert (package_dir / "stereo.json").exists()
    assert (package_dir / "summary.md").exists()
    assert "calibration_opencv.yaml" in package["files"]
    assert verification["accepted"] is True
    assert verification["opencv_yaml"]["accepted"] is True
