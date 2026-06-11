from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_calibrate_run_solves_captured_mono_session(tmp_path: Path) -> None:
    session_dir = tmp_path / "checkerboard_session"
    run_dir = tmp_path / "calibration_run"
    assert (
        main(
            [
                "capture",
                "passive",
                "--config",
                "configs/default_checkerboard_capture.yaml",
                "--output",
                str(session_dir),
                "--views",
                "4",
                "--dry-run",
            ]
        )
        == 0
    )

    exit_code = main(["calibrate", "run", "--session", str(session_dir), "--output", str(run_dir)])

    assert exit_code == 0
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    calibration = json.loads((run_dir / "calibration.json").read_text(encoding="utf-8"))
    observations = json.loads((run_dir / "observations.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "ready"
    assert manifest["method"] == "checkerboard.mono.opencv"
    assert calibration["status"] == "ready"
    assert observations["views"][0]["accepted"] is True
    assert (run_dir / "summary.md").exists()


def test_compare_mono_and_stereo_wrap_experiment_runner(tmp_path: Path) -> None:
    mono_dir = tmp_path / "mono_compare"
    stereo_dir = tmp_path / "stereo_compare"

    assert (
        main(
            [
                "compare",
                "mono",
                "--config",
                "experiments/definitions/synthetic_mono_smoke.yaml",
                "--output",
                str(mono_dir),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "compare",
                "stereo",
                "--config",
                "experiments/definitions/synthetic_stereo_smoke.yaml",
                "--output",
                str(stereo_dir),
            ]
        )
        == 0
    )

    mono_result = json.loads((mono_dir / "result.json").read_text(encoding="utf-8"))
    stereo_result = json.loads((stereo_dir / "result.json").read_text(encoding="utf-8"))
    assert mono_result["dataset"]["topology"] == "mono"
    assert stereo_result["dataset"]["topology"] == "stereo"
    assert (mono_dir / "review.html").exists()
    assert (stereo_dir / "prediction.json").exists()


def test_compare_mono_can_consume_captured_session(tmp_path: Path) -> None:
    session_dir = tmp_path / "checkerboard_session"
    compare_dir = tmp_path / "session_compare"
    assert (
        main(
            [
                "capture",
                "passive",
                "--config",
                "configs/default_checkerboard_capture.yaml",
                "--output",
                str(session_dir),
                "--views",
                "4",
                "--dry-run",
            ]
        )
        == 0
    )

    exit_code = main(["compare", "mono", "--session", str(session_dir), "--output", str(compare_dir)])

    assert exit_code == 0
    result = json.loads((compare_dir / "result.json").read_text(encoding="utf-8"))
    manifest = json.loads((compare_dir / "manifest.json").read_text(encoding="utf-8"))
    assert result["status"] == "ready"
    assert result["dataset"]["session"] == str(session_dir)
    assert result["recommendation"] == "checkerboard.mono.opencv"
    assert manifest["prediction"] == "prediction.json"
    assert (compare_dir / "artifacts" / "checkerboard_mono_opencv_calibration.json").exists()
    assert (compare_dir / "review.html").exists()


def test_hardware_validate_rejects_dry_run_protocol_outputs(tmp_path: Path) -> None:
    session_dir = tmp_path / "checkerboard_session"
    report_path = tmp_path / "hardware_validation.json"
    markdown_path = tmp_path / "hardware_validation.md"
    assert (
        main(
            [
                "capture",
                "passive",
                "--config",
                "configs/default_checkerboard_capture.yaml",
                "--output",
                str(session_dir),
                "--views",
                "2",
                "--dry-run",
            ]
        )
        == 0
    )

    exit_code = main(
        [
            "hardware",
            "validate",
            "--capture",
            str(session_dir),
            "--min-accepted-views",
            "2",
            "--output",
            str(report_path),
            "--markdown-output",
            str(markdown_path),
        ]
    )

    assert exit_code == 1
    report = json.loads(report_path.read_text(encoding="utf-8"))
    markdown = markdown_path.read_text(encoding="utf-8")
    assert report["accepted"] is False
    assert any(check["name"] == "capture is not dry-run" and not check["accepted"] for check in report["checks"])
    assert "# Hardware Validation Result" in markdown
    assert "capture is not dry-run" in markdown

    evidence_path = tmp_path / "hardware_evidence.md"
    evidence_exit_code = main(["hardware", "evidence", "--validation", str(report_path), "--output", str(evidence_path)])
    evidence = evidence_path.read_text(encoding="utf-8")
    assert evidence_exit_code == 1
    assert "# Hardware Validation Evidence" in evidence
    assert "do not mark the real USB-camera gate complete" in evidence
    assert "capture is not dry-run" in evidence

    final_validation_path = tmp_path / "final_hardware_validation.json"
    final_evidence_path = tmp_path / "final_hardware_evidence.md"
    final_status_path = tmp_path / "final_hardware_status.json"
    final_status_markdown_path = tmp_path / "final_hardware_status.md"
    finalize_exit_code = main(
        [
            "hardware",
            "finalize",
            "--probe-report",
            str(tmp_path / "missing_probe.json"),
            "--capture",
            str(session_dir),
            "--validation-output",
            str(final_validation_path),
            "--evidence-output",
            str(final_evidence_path),
            "--status-output",
            str(final_status_path),
            "--status-markdown-output",
            str(final_status_markdown_path),
            "--min-accepted-views",
            "2",
        ]
    )
    final_validation = json.loads(final_validation_path.read_text(encoding="utf-8"))
    final_status = json.loads(final_status_path.read_text(encoding="utf-8"))
    final_status_markdown = final_status_markdown_path.read_text(encoding="utf-8")
    assert finalize_exit_code == 1
    assert final_validation["accepted"] is False
    assert final_evidence_path.exists()
    assert final_status["accepted"] is False
    assert any(check["name"] == "final validation json exists" and check["accepted"] for check in final_status["final_report_checks"])
    assert any(check["name"] == "final validation json is accepted" and not check["accepted"] for check in final_status["final_report_checks"])
    assert "Final Report Failed Checks" in final_status_markdown

    status_bound_evidence_path = tmp_path / "status_bound_hardware_evidence.md"
    status_bound_exit_code = main(
        [
            "hardware",
            "evidence",
            "--validation",
            str(final_validation_path),
            "--status",
            str(final_status_path),
            "--output",
            str(status_bound_evidence_path),
        ]
    )
    status_bound_evidence = status_bound_evidence_path.read_text(encoding="utf-8")
    assert status_bound_exit_code == 1
    assert "final_status_accepted: false" in status_bound_evidence
    assert "| Incomplete |" in status_bound_evidence


def test_hardware_probe_writes_environment_report(tmp_path: Path) -> None:
    report_path = tmp_path / "hardware_probe.json"

    exit_code = main(["hardware", "probe", "--output", str(report_path)])

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert exit_code in {0, 1}
    assert report["status"] in {"ready", "partial"}
    assert "video_devices" in report
    assert "does not open the camera" in report["notes"][0]


def test_hardware_status_writes_next_step_report(tmp_path: Path) -> None:
    probe_path = tmp_path / "hardware_probe.json"
    report_path = tmp_path / "hardware_status.json"
    markdown_path = tmp_path / "hardware_status.md"
    validation_path = tmp_path / "hardware_validation.json"
    evidence_path = tmp_path / "hardware_evidence.md"

    exit_code = main(
        [
            "hardware",
            "status",
            "--probe-report",
            str(probe_path),
            "--capture",
            str(tmp_path / "capture"),
            "--capture-audit",
            str(tmp_path / "capture_audit.json"),
            "--calibration",
            str(tmp_path / "calibration"),
            "--comparison",
            str(tmp_path / "comparison"),
            "--phase",
            str(tmp_path / "phase"),
            "--phase-comparison",
            str(tmp_path / "phase_comparison"),
            "--validation-output",
            str(validation_path),
            "--evidence-output",
            str(evidence_path),
            "--output",
            str(report_path),
            "--markdown-output",
            str(markdown_path),
        ]
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))
    markdown = markdown_path.read_text(encoding="utf-8")
    assert exit_code in {0, 1}
    assert report["status"] in {"ready", "partial"}
    assert report["next_commands"]
    assert report["missing_paths"][0] == str(probe_path)
    assert str(validation_path) in report["missing_paths"]
    assert str(validation_path.with_suffix(".md")) in report["missing_paths"]
    assert str(evidence_path) in report["missing_paths"]
    assert "hardware probe" in report["next_commands"][0]
    assert any("capture phase-gui" in command for command in report["next_commands"])
    assert any("--phase-comparison" in command for command in report["next_commands"])
    assert "--capture-audit" in report["next_commands"][-1]
    assert "--probe-report" in report["next_commands"][-1]
    assert "--validation-output" in report["next_commands"][-1]
    assert "--evidence-output" in report["next_commands"][-1]
    assert f"--status-output {report_path}" in report["next_commands"][-1]
    assert f"--status-markdown-output {markdown_path}" in report["next_commands"][-1]
    assert "# Hardware Validation Status" in markdown
    assert "capture phase-gui" in markdown
    assert "hardware finalize" in report["next_commands"][-1]
    assert str(evidence_path) in report["next_commands"][-1]
