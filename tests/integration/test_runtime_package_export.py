from __future__ import annotations

import json
from pathlib import Path

import pytest

from camera_calib_lab.cli import main


@pytest.mark.parametrize(
    ("config_path", "expected_topology", "expected_method", "topology_file"),
    (
        (
            "experiments/definitions/synthetic_mono_smoke.yaml",
            "mono",
            "checkerboard.mono.opencv",
            "mono.json",
        ),
        (
            "experiments/definitions/synthetic_stereo_smoke.yaml",
            "stereo",
            "charuco.stereo.opencv",
            "stereo.json",
        ),
    ),
)
def test_runtime_package_export_and_verify_contract(
    config_path: str,
    expected_topology: str,
    expected_method: str,
    topology_file: str,
    tmp_path: Path,
) -> None:
    run_dir = tmp_path / Path(config_path).stem
    package_dir = tmp_path / "package"
    verify_dir = tmp_path / "verify"

    assert main(
        [
            "experiment",
            "run",
            "--config",
            config_path,
            "--output",
            str(run_dir),
        ]
    ) == 0
    assert main(["package", "export", "--run", str(run_dir), "--output", str(package_dir)]) == 0
    assert main(["package", "verify", "--package-dir", str(package_dir), "--output", str(verify_dir)]) == 0

    package = json.loads((package_dir / "package.json").read_text(encoding="utf-8"))
    verification = json.loads((verify_dir / "verification.json").read_text(encoding="utf-8"))
    export_verification = json.loads((package_dir / "verification.json").read_text(encoding="utf-8"))
    summary = (package_dir / "summary.md").read_text(encoding="utf-8")

    assert package["schema_version"] == 1
    assert package["status"] == "ready"
    assert package["topology"] == expected_topology
    assert package["method_id"] == expected_method
    assert package["source_run"] == str(run_dir)
    assert set(package["files"]) >= {
        "calibration.json",
        "calibration_opencv.yaml",
        "package.json",
        "summary.md",
        "verification.json",
        topology_file,
    }
    assert all((package_dir / name).is_file() for name in package["files"])
    assert export_verification["accepted"] is True
    assert export_verification["method_id"] == expected_method
    assert export_verification["topology"] == expected_topology
    assert verification["accepted"] is True
    assert verification["opencv_yaml"]["accepted"] is True
    assert verification["method_id"] == expected_method
    assert verification["topology"] == expected_topology
    assert "## Files" in summary
    assert "## Verification" in summary
    assert f"- topology: {expected_topology}" in summary
    assert "- accepted: True" in summary
