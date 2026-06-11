from __future__ import annotations

import json
from pathlib import Path

import pytest

from camera_calib_lab.cli import main
from camera_calib_lab.diagnostics.hardware_validation import hardware_completion_bundle_markdown
from camera_calib_lab.io.json_io import write_json


def completion_audit_fixture() -> str:
    return "\n".join(
        [
            "# CameraCalibLab Rebuild Completion Audit",
            "",
            "## Requirement Audit",
            "",
            "| Requirement | Evidence | Status |",
            "|---|---|---|",
            "| Real USB camera method comparisons | no accepted hardware artifact set is saved yet | Incomplete |",
            "",
            "## Completion Decision",
            "",
            "Do not mark the active rebuild goal complete yet.",
            "",
        ]
    )


def test_hardware_complete_help_explains_artifact_only_final_bundle(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["hardware", "complete", "--help"])

    help_text = capsys.readouterr().out
    normalized_help = " ".join(help_text.split())
    assert exc.value.code == 0
    assert "artifact-only final hardware completion bundle" in normalized_help
    assert "does not reopen cameras or regenerate captures" in normalized_help
    assert "Final hardware completion bundle JSON output path" in normalized_help
    assert "Final hardware completion bundle Markdown output path" in normalized_help


def test_hardware_audit_help_explains_audit_ready_update(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["hardware", "audit", "--help"])

    help_text = capsys.readouterr().out
    normalized_help = " ".join(help_text.split())
    assert exc.value.code == 0
    assert "update the completion audit to Audit Ready" in normalized_help
    assert "Final hardware status JSON written by hardware finalize" in normalized_help
    assert "Status-bound hardware evidence Markdown" in normalized_help
    assert "Completion audit Markdown to update after the Audit Ready gate passes" in normalized_help


def test_hardware_status_help_explains_final_command_chain(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["hardware", "status", "--help"])

    normalized_help = " ".join(capsys.readouterr().out.split())
    assert exc.value.code == 0
    assert "without opening cameras" in normalized_help
    assert "hardware finalize, audit, and complete commands" in normalized_help
    assert "Final hardware completion bundle JSON output path used by hardware complete" in normalized_help
    assert "Where hardware audit writes the Audit Ready completion audit" in normalized_help


def test_hardware_finalize_help_explains_audit_ready_handoff(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["hardware", "finalize", "--help"])

    normalized_help = " ".join(capsys.readouterr().out.split())
    assert exc.value.code == 0
    assert "write final validation/status/evidence files" in normalized_help
    assert "update the completion audit to Audit Ready" in normalized_help
    assert "prepare paths for hardware complete" in normalized_help
    assert "Final status-bound hardware evidence Markdown output path" in normalized_help


def test_hardware_probe_help_explains_non_invasive_check(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["hardware", "probe", "--help"])

    normalized_help = " ".join(capsys.readouterr().out.split())
    assert exc.value.code == 0
    assert "without opening cameras or reading frames" in normalized_help
    assert "Optional hardware probe JSON output path" in normalized_help


def test_hardware_validate_help_explains_real_artifact_rejection(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["hardware", "validate", "--help"])

    normalized_help = " ".join(capsys.readouterr().out.split())
    assert exc.value.code == 0
    assert "Dry-run, synthetic, stale, or session-mismatched artifacts are rejected" in normalized_help
    assert "Passive real-camera capture session directory" in normalized_help
    assert "Strict/relaxed phase method-comparison output directory" in normalized_help


def test_hardware_evidence_help_explains_status_binding(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["hardware", "evidence", "--help"])

    normalized_help = " ".join(capsys.readouterr().out.split())
    assert exc.value.code == 0
    assert "Pass --status to bind the evidence to an accepted final status" in normalized_help
    assert "before the Audit Ready gate" in normalized_help
    assert "Hardware validation JSON produced by hardware validate or hardware finalize" in normalized_help


def write_real_like_hardware_artifacts(tmp_path: Path) -> dict[str, Path]:
    probe_report_path = tmp_path / "probe.json"
    capture_dir = tmp_path / "capture"
    capture_audit_path = tmp_path / "capture_audit.json"
    calibration_dir = tmp_path / "calibration"
    comparison_dir = tmp_path / "comparison"
    phase_dir = tmp_path / "phase"
    phase_comparison_dir = tmp_path / "phase_comparison"
    for path in [capture_dir, calibration_dir, comparison_dir, phase_dir, phase_comparison_dir]:
        path.mkdir()
    write_json(probe_report_path, {"status": "ready", "accepted": True, "video_devices": ["/dev/video0"], "display": {"DISPLAY": ":0"}})
    write_json(capture_dir / "manifest.json", {"status": "ready", "dry_run": False, "frame_count": 12})
    write_json(
        capture_dir / "session.json",
        {"session_id": "hardware_checkerboard_mono", "source": "real", "frames": [{"view_id": f"view{index:03d}"} for index in range(12)]},
    )
    write_json(capture_audit_path, {"session_id": "hardware_checkerboard_mono", "status": "ready", "missing_frame_count": 0, "unreadable_frame_count": 0, "frame_set_count": 12})
    write_json(calibration_dir / "manifest.json", {"status": "ready", "session": str(capture_dir)})
    write_json(calibration_dir / "calibration.json", {"status": "ready", "metrics": {"validation_rms_px": 0.42}})
    (calibration_dir / "summary.md").write_text("# Calibration\n", encoding="utf-8")
    write_json(comparison_dir / "manifest.json", {"status": "ready"})
    write_json(comparison_dir / "result.json", {"status": "ready", "dataset": {"source": "real", "session": str(capture_dir)}, "rankings": [{"rank": 1, "method": "checkerboard.mono.opencv"}]})
    (comparison_dir / "review.html").write_text("<!doctype html>\n", encoding="utf-8")
    write_json(comparison_dir / "prediction.json", {"status": "ready"})
    (comparison_dir / "artifacts").mkdir()
    (comparison_dir / "artifacts" / "ranking.csv").write_text("rank,method\n1,checkerboard.mono.opencv\n", encoding="utf-8")
    (comparison_dir / "artifacts" / "ranking.svg").write_text("<svg></svg>\n", encoding="utf-8")
    write_json(phase_dir / "capture_manifest.json", {"status": "ready", "session_root": str(phase_dir), "frame_set_count": 3, "phase_frame_count": 2})
    write_json(
        phase_dir / "session.json",
        {
            "session_id": "hardware_phase_session",
            "source": "real",
            "frames": [{"view_id": f"phase_view{index:03d}", "frame_role": "phase_sequence", "frame_paths": [f"frames/view{index:03d}/frame000.png", f"frames/view{index:03d}/frame001.png"]} for index in range(3)],
        },
    )
    write_json(phase_comparison_dir / "manifest.json", {"status": "ready"})
    write_json(
        phase_comparison_dir / "result.json",
        {
            "status": "ready",
            "dataset": {"source": "real", "session": str(phase_dir)},
            "methods": ["phase.mono.reprojection.strict", "phase.mono.reprojection.relaxed"],
            "rankings": [{"rank": 1, "method": "phase.mono.reprojection.strict"}, {"rank": 2, "method": "phase.mono.reprojection.relaxed"}],
        },
    )
    (phase_comparison_dir / "review.html").write_text("<!doctype html>\n", encoding="utf-8")
    write_json(phase_comparison_dir / "prediction.json", {"status": "ready"})
    (phase_comparison_dir / "artifacts").mkdir()
    (phase_comparison_dir / "artifacts" / "ranking.csv").write_text("rank,method\n1,phase.mono.reprojection.strict\n", encoding="utf-8")
    (phase_comparison_dir / "artifacts" / "ranking.svg").write_text("<svg></svg>\n", encoding="utf-8")
    return {
        "probe": probe_report_path,
        "capture": capture_dir,
        "capture_audit": capture_audit_path,
        "calibration": calibration_dir,
        "comparison": comparison_dir,
        "phase": phase_dir,
        "phase_comparison": phase_comparison_dir,
    }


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
    final_audit_path = tmp_path / "final_hardware_completion_audit.json"
    final_audit_markdown_path = tmp_path / "final_hardware_completion_audit.md"
    final_completion_audit_path = tmp_path / "final_completion_audit.md"
    final_completion_audit_output_path = tmp_path / "final_updated_completion_audit.md"
    final_completion_audit_path.write_text(completion_audit_fixture(), encoding="utf-8")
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
            "--hardware-audit-output",
            str(final_audit_path),
            "--hardware-audit-markdown-output",
            str(final_audit_markdown_path),
            "--completion-audit",
            str(final_completion_audit_path),
            "--completion-audit-output",
            str(final_completion_audit_output_path),
            "--min-accepted-views",
            "2",
        ]
    )
    final_validation = json.loads(final_validation_path.read_text(encoding="utf-8"))
    final_status = json.loads(final_status_path.read_text(encoding="utf-8"))
    final_audit = json.loads(final_audit_path.read_text(encoding="utf-8"))
    final_status_markdown = final_status_markdown_path.read_text(encoding="utf-8")
    assert finalize_exit_code == 1
    assert final_validation["accepted"] is False
    assert final_evidence_path.exists()
    assert "final_status_accepted" not in final_evidence_path.read_text(encoding="utf-8")
    assert final_status["accepted"] is False
    assert final_audit["accepted"] is False
    assert "hardware audit must be accepted" in final_audit["completion_audit_error"]
    assert "# Hardware Completion Audit Gate" in final_audit_markdown_path.read_text(encoding="utf-8")
    assert not final_completion_audit_output_path.exists()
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

    completion_audit_path = tmp_path / "completion_audit.md"
    completion_audit_output_path = tmp_path / "updated_completion_audit.md"
    completion_audit_path.write_text(completion_audit_fixture(), encoding="utf-8")
    audit_exit_code = main(
        [
            "hardware",
            "audit",
            "--status",
            str(final_status_path),
            "--evidence",
            str(status_bound_evidence_path),
            "--completion-audit",
            str(completion_audit_path),
            "--completion-audit-output",
            str(completion_audit_output_path),
        ]
    )
    assert audit_exit_code == 1
    assert not completion_audit_output_path.exists()
    assert completion_audit_path.read_text(encoding="utf-8") == completion_audit_fixture()

    completion_report_path = tmp_path / "rejected_completion_bundle.json"
    completion_report_markdown_path = tmp_path / "rejected_completion_bundle.md"
    completion_exit_code = main(
        [
            "hardware",
            "complete",
            "--status",
            str(final_status_path),
            "--evidence",
            str(status_bound_evidence_path),
            "--hardware-audit",
            str(final_audit_path),
            "--hardware-audit-markdown",
            str(final_audit_markdown_path),
            "--completion-audit",
            str(final_completion_audit_path),
            "--output",
            str(completion_report_path),
            "--markdown-output",
            str(completion_report_markdown_path),
        ]
    )
    completion_report = json.loads(completion_report_path.read_text(encoding="utf-8"))
    assert completion_exit_code == 1
    assert completion_report["accepted"] is False
    assert any(check["name"] == "status-bound evidence gate is accepted" and not check["accepted"] for check in completion_report["checks"])
    assert any(check["name"] == "hardware completion audit json is accepted" and not check["accepted"] for check in completion_report["checks"])
    assert "# Hardware Completion Bundle" in completion_report_markdown_path.read_text(encoding="utf-8")


def test_hardware_probe_writes_environment_report(tmp_path: Path) -> None:
    report_path = tmp_path / "hardware_probe.json"

    exit_code = main(["hardware", "probe", "--output", str(report_path)])

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert exit_code in {0, 1}
    assert report["status"] in {"ready", "partial"}
    assert "video_devices" in report
    assert "does not open the camera" in report["notes"][0]


def test_hardware_finalize_accepts_real_like_protocol_outputs(tmp_path: Path) -> None:
    paths = write_real_like_hardware_artifacts(tmp_path)
    validation_path = tmp_path / "hardware_validation.json"
    evidence_path = tmp_path / "hardware_evidence.md"
    status_path = tmp_path / "hardware_status.json"
    status_markdown_path = tmp_path / "hardware_status.md"
    audit_path = tmp_path / "hardware_completion_audit.json"
    audit_markdown_path = tmp_path / "hardware_completion_audit.md"
    completion_audit_path = tmp_path / "completion_audit.md"
    completion_audit_output_path = tmp_path / "updated_completion_audit.md"
    completion_audit_path.write_text(completion_audit_fixture(), encoding="utf-8")

    exit_code = main(
        [
            "hardware",
            "finalize",
            "--probe-report",
            str(paths["probe"]),
            "--capture",
            str(paths["capture"]),
            "--capture-audit",
            str(paths["capture_audit"]),
            "--calibration",
            str(paths["calibration"]),
            "--comparison",
            str(paths["comparison"]),
            "--phase",
            str(paths["phase"]),
            "--phase-comparison",
            str(paths["phase_comparison"]),
            "--validation-output",
            str(validation_path),
            "--evidence-output",
            str(evidence_path),
            "--status-output",
            str(status_path),
            "--status-markdown-output",
            str(status_markdown_path),
            "--hardware-audit-output",
            str(audit_path),
            "--hardware-audit-markdown-output",
            str(audit_markdown_path),
            "--completion-audit",
            str(completion_audit_path),
            "--completion-audit-output",
            str(completion_audit_output_path),
        ]
    )

    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    status = json.loads(status_path.read_text(encoding="utf-8"))
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    audit_markdown = audit_markdown_path.read_text(encoding="utf-8")
    updated_completion_audit = completion_audit_output_path.read_text(encoding="utf-8")
    evidence = evidence_path.read_text(encoding="utf-8")
    assert exit_code == 0
    assert validation["accepted"] is True
    assert status["accepted"] is True
    assert audit["accepted"] is True
    assert audit["completion_audit_output"] == str(completion_audit_output_path)
    assert status["inputs"]["hardware_audit_output"] == str(audit_path)
    assert status["inputs"]["hardware_audit_markdown_output"] == str(audit_markdown_path)
    assert status["inputs"]["completion_audit_path"] == str(completion_audit_path)
    assert status["inputs"]["completion_audit_output"] == str(completion_audit_output_path)
    assert "hardware audit" in status["next_commands"][-2]
    assert f"--output {audit_path}" in status["next_commands"][-2]
    assert f"--completion-audit-output {completion_audit_output_path}" in status["next_commands"][-2]
    assert "hardware complete" in status["next_commands"][-1]
    assert f"--hardware-audit {audit_path}" in status["next_commands"][-1]
    assert f"--completion-audit {completion_audit_output_path}" in status["next_commands"][-1]
    assert all(check["accepted"] for check in status["final_report_checks"])
    assert all(check["accepted"] for check in audit["checks"])
    assert any(check["name"] == "completion audit output written" and check["accepted"] for check in audit["checks"])
    assert "# Hardware Completion Audit Gate" in audit_markdown
    assert f"- completion_audit_path: `{completion_audit_path}`" in audit_markdown
    assert f"- completion_audit_output: `{completion_audit_output_path}`" in audit_markdown
    assert "- completion_audit_updated: true" in audit_markdown
    assert "final_status_accepted: true" in evidence
    assert "| Audit Ready |" in evidence
    assert "| Real USB camera method comparisons | `hardware audit` accepted status-bound final hardware evidence" in updated_completion_audit
    assert "`hardware complete` must still accept the final bundle" in updated_completion_audit
    assert "| Audit Ready |" in updated_completion_audit

    audit_exit_code = main(
        [
            "hardware",
            "audit",
            "--status",
            str(status_path),
            "--evidence",
            str(evidence_path),
            "--output",
            str(audit_path),
            "--markdown-output",
            str(audit_markdown_path),
            "--completion-audit",
            str(completion_audit_path),
            "--completion-audit-output",
            str(completion_audit_output_path),
        ]
    )
    rerun_audit = json.loads(audit_path.read_text(encoding="utf-8"))
    rerun_audit_markdown = audit_markdown_path.read_text(encoding="utf-8")
    rerun_updated_completion_audit = completion_audit_output_path.read_text(encoding="utf-8")
    assert audit_exit_code == 0
    assert rerun_audit["accepted"] is True
    assert rerun_audit["completion_audit_output"] == str(completion_audit_output_path)
    assert all(check["accepted"] for check in rerun_audit["checks"])
    assert any(check["name"] == "completion audit output written" and check["accepted"] for check in rerun_audit["checks"])
    assert "# Hardware Completion Audit Gate" in rerun_audit_markdown
    assert "| Real USB camera method comparisons | `hardware audit` accepted status-bound final hardware evidence" in rerun_updated_completion_audit
    assert "`hardware complete` must still accept the final bundle" in rerun_updated_completion_audit
    assert "| Audit Ready |" in rerun_updated_completion_audit
    assert "| Achieved |" not in rerun_updated_completion_audit

    completion_report_path = tmp_path / "hardware_completion_bundle.json"
    completion_report_markdown_path = tmp_path / "hardware_completion_bundle.md"
    completion_exit_code = main(
        [
            "hardware",
            "complete",
            "--status",
            str(status_path),
            "--evidence",
            str(evidence_path),
            "--hardware-audit",
            str(audit_path),
            "--hardware-audit-markdown",
            str(audit_markdown_path),
            "--completion-audit",
            str(completion_audit_output_path),
            "--output",
            str(completion_report_path),
            "--markdown-output",
            str(completion_report_markdown_path),
        ]
    )
    completion_report = json.loads(completion_report_path.read_text(encoding="utf-8"))
    completion_report_markdown = completion_report_markdown_path.read_text(encoding="utf-8")
    assert completion_exit_code == 0
    assert completion_report["accepted"] is True
    assert all(check["accepted"] for check in completion_report["checks"])
    assert completion_report["completion_audit_path"] == str(completion_audit_output_path)
    assert completion_report["completion_bundle_output"] == str(completion_report_path)
    assert completion_report["completion_bundle_markdown_output"] == str(completion_report_markdown_path)
    assert any(check["name"] == "completion bundle json output written" and check["accepted"] for check in completion_report["checks"])
    assert any(check["name"] == "completion bundle markdown output written" and check["accepted"] for check in completion_report["checks"])
    assert any(check["name"] == "completion bundle json output written" and check["evidence"]["final_readback_matches"] for check in completion_report["checks"])
    assert any(check["name"] == "completion bundle markdown output written" and check["evidence"]["final_readback_matches"] for check in completion_report["checks"])
    assert any(check["name"] == "completion audit cites current status path" and check["accepted"] for check in completion_report["checks"])
    assert any(check["name"] == "completion audit cites current evidence path" and check["accepted"] for check in completion_report["checks"])
    assert any(check["name"] == "completion audit decision requires hardware complete" and check["accepted"] for check in completion_report["checks"])
    assert json.loads(completion_report_path.read_text(encoding="utf-8")) == completion_report
    assert completion_report_markdown == hardware_completion_bundle_markdown(completion_report)
    assert "# Hardware Completion Bundle" in completion_report_markdown
    assert "- accepted: true" in completion_report_markdown
    assert "This accepted bundle is the final hardware gate evidence" in completion_report_markdown
    assert f"- completion_bundle_output: `{completion_report_path}`" in completion_report_markdown

    rerun_completion_exit_code = main(
        [
            "hardware",
            "complete",
            "--status",
            str(status_path),
            "--evidence",
            str(evidence_path),
            "--hardware-audit",
            str(audit_path),
            "--hardware-audit-markdown",
            str(audit_markdown_path),
            "--completion-audit",
            str(completion_audit_output_path),
            "--output",
            str(completion_report_path),
            "--markdown-output",
            str(completion_report_markdown_path),
        ]
    )
    rerun_completion_report = json.loads(completion_report_path.read_text(encoding="utf-8"))
    rerun_completion_report_markdown = completion_report_markdown_path.read_text(encoding="utf-8")
    assert rerun_completion_exit_code == 0
    assert rerun_completion_report == completion_report
    assert rerun_completion_report_markdown == completion_report_markdown

    blocked_parent = tmp_path / "not_a_completion_directory"
    blocked_parent.write_text("not a directory", encoding="utf-8")
    rejected_completion_markdown_path = tmp_path / "rejected_hardware_completion_bundle.md"
    rejected_completion_exit_code = main(
        [
            "hardware",
            "complete",
            "--status",
            str(status_path),
            "--evidence",
            str(evidence_path),
            "--hardware-audit",
            str(audit_path),
            "--hardware-audit-markdown",
            str(audit_markdown_path),
            "--completion-audit",
            str(completion_audit_output_path),
            "--output",
            str(blocked_parent / "hardware_completion_bundle.json"),
            "--markdown-output",
            str(rejected_completion_markdown_path),
        ]
    )
    rejected_completion_markdown = rejected_completion_markdown_path.read_text(encoding="utf-8")
    assert rejected_completion_exit_code == 1
    assert "completion bundle json output written" in rejected_completion_markdown
    assert "not_a_completion_directory" in rejected_completion_markdown

    stale_audit_markdown_path = tmp_path / "stale_hardware_completion_audit.md"
    stale_audit_markdown_path.write_text("# Hardware Completion Audit Gate\n\n- accepted: true\n", encoding="utf-8")
    stale_completion_report_path = tmp_path / "stale_hardware_completion_bundle.json"
    stale_completion_exit_code = main(
        [
            "hardware",
            "complete",
            "--status",
            str(status_path),
            "--evidence",
            str(evidence_path),
            "--hardware-audit",
            str(audit_path),
            "--hardware-audit-markdown",
            str(stale_audit_markdown_path),
            "--completion-audit",
            str(completion_audit_output_path),
            "--output",
            str(stale_completion_report_path),
        ]
    )
    stale_completion_report = json.loads(stale_completion_report_path.read_text(encoding="utf-8"))
    assert stale_completion_exit_code == 1
    assert any(check["name"] == "hardware completion audit markdown matches json" and not check["accepted"] for check in stale_completion_report["checks"])

    wrong_completion_audit_path = tmp_path / "wrong_updated_completion_audit.md"
    wrong_completion_audit_path.write_text(
        updated_completion_audit.replace(str(evidence_path), str(tmp_path / "other_hardware_evidence.md")),
        encoding="utf-8",
    )
    wrong_completion_report_path = tmp_path / "wrong_hardware_completion_bundle.json"
    wrong_completion_exit_code = main(
        [
            "hardware",
            "complete",
            "--status",
            str(status_path),
            "--evidence",
            str(evidence_path),
            "--hardware-audit",
            str(audit_path),
            "--hardware-audit-markdown",
            str(audit_markdown_path),
            "--completion-audit",
            str(wrong_completion_audit_path),
            "--output",
            str(wrong_completion_report_path),
        ]
    )
    wrong_completion_report = json.loads(wrong_completion_report_path.read_text(encoding="utf-8"))
    assert wrong_completion_exit_code == 1
    assert any(check["name"] == "completion audit cites current evidence path" and not check["accepted"] for check in wrong_completion_report["checks"])

    premature_completion_audit_path = tmp_path / "premature_updated_completion_audit.md"
    premature_completion_audit_path.write_text(
        rerun_updated_completion_audit.replace("| Audit Ready |", "| Achieved |"),
        encoding="utf-8",
    )
    premature_completion_report_path = tmp_path / "premature_hardware_completion_bundle.json"
    premature_completion_exit_code = main(
        [
            "hardware",
            "complete",
            "--status",
            str(status_path),
            "--evidence",
            str(evidence_path),
            "--hardware-audit",
            str(audit_path),
            "--hardware-audit-markdown",
            str(audit_markdown_path),
            "--completion-audit",
            str(premature_completion_audit_path),
            "--output",
            str(premature_completion_report_path),
        ]
    )
    premature_completion_report = json.loads(premature_completion_report_path.read_text(encoding="utf-8"))
    assert premature_completion_exit_code == 1
    assert any(
        check["name"] == "completion audit marks real USB row audit-ready" and not check["accepted"]
        for check in premature_completion_report["checks"]
    )
    assert any(
        check["name"] == "completion audit does not pre-mark real USB row achieved" and not check["accepted"]
        for check in premature_completion_report["checks"]
    )


def test_hardware_finalize_rejects_malformed_completion_audit_source(tmp_path: Path) -> None:
    paths = write_real_like_hardware_artifacts(tmp_path)
    validation_path = tmp_path / "hardware_validation.json"
    evidence_path = tmp_path / "hardware_evidence.md"
    status_path = tmp_path / "hardware_status.json"
    status_markdown_path = tmp_path / "hardware_status.md"
    audit_path = tmp_path / "hardware_completion_audit.json"
    audit_markdown_path = tmp_path / "hardware_completion_audit.md"
    completion_audit_path = tmp_path / "completion_audit.md"
    completion_audit_output_path = tmp_path / "updated_completion_audit.md"
    completion_audit_path.write_text("# Audit Without Real USB Row\n", encoding="utf-8")

    exit_code = main(
        [
            "hardware",
            "finalize",
            "--probe-report",
            str(paths["probe"]),
            "--capture",
            str(paths["capture"]),
            "--capture-audit",
            str(paths["capture_audit"]),
            "--calibration",
            str(paths["calibration"]),
            "--comparison",
            str(paths["comparison"]),
            "--phase",
            str(paths["phase"]),
            "--phase-comparison",
            str(paths["phase_comparison"]),
            "--validation-output",
            str(validation_path),
            "--evidence-output",
            str(evidence_path),
            "--status-output",
            str(status_path),
            "--status-markdown-output",
            str(status_markdown_path),
            "--hardware-audit-output",
            str(audit_path),
            "--hardware-audit-markdown-output",
            str(audit_markdown_path),
            "--completion-audit",
            str(completion_audit_path),
            "--completion-audit-output",
            str(completion_audit_output_path),
        ]
    )

    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    status = json.loads(status_path.read_text(encoding="utf-8"))
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    audit_markdown = audit_markdown_path.read_text(encoding="utf-8")
    assert exit_code == 1
    assert validation["accepted"] is True
    assert status["accepted"] is True
    assert audit["accepted"] is False
    assert "exactly one real USB-camera requirement row" in audit["completion_audit_error"]
    assert any(check["name"] == "completion audit updated" and not check["accepted"] for check in audit["checks"])
    assert "# Hardware Completion Audit Gate" in audit_markdown
    assert f"- completion_audit_path: `{completion_audit_path}`" in audit_markdown
    assert "- completion_audit_updated: false" in audit_markdown
    assert "completion_audit_error" in audit_markdown
    assert not completion_audit_output_path.exists()


def test_hardware_finalize_rejects_unwritable_completion_audit_output(tmp_path: Path) -> None:
    paths = write_real_like_hardware_artifacts(tmp_path)
    validation_path = tmp_path / "hardware_validation.json"
    evidence_path = tmp_path / "hardware_evidence.md"
    status_path = tmp_path / "hardware_status.json"
    status_markdown_path = tmp_path / "hardware_status.md"
    audit_path = tmp_path / "hardware_completion_audit.json"
    audit_markdown_path = tmp_path / "hardware_completion_audit.md"
    completion_audit_path = tmp_path / "completion_audit.md"
    blocked_parent = tmp_path / "not_a_directory"
    completion_audit_output_path = blocked_parent / "updated_completion_audit.md"
    completion_audit_path.write_text(completion_audit_fixture(), encoding="utf-8")
    blocked_parent.write_text("not a directory", encoding="utf-8")

    exit_code = main(
        [
            "hardware",
            "finalize",
            "--probe-report",
            str(paths["probe"]),
            "--capture",
            str(paths["capture"]),
            "--capture-audit",
            str(paths["capture_audit"]),
            "--calibration",
            str(paths["calibration"]),
            "--comparison",
            str(paths["comparison"]),
            "--phase",
            str(paths["phase"]),
            "--phase-comparison",
            str(paths["phase_comparison"]),
            "--validation-output",
            str(validation_path),
            "--evidence-output",
            str(evidence_path),
            "--status-output",
            str(status_path),
            "--status-markdown-output",
            str(status_markdown_path),
            "--hardware-audit-output",
            str(audit_path),
            "--hardware-audit-markdown-output",
            str(audit_markdown_path),
            "--completion-audit",
            str(completion_audit_path),
            "--completion-audit-output",
            str(completion_audit_output_path),
        ]
    )

    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    status = json.loads(status_path.read_text(encoding="utf-8"))
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    audit_markdown = audit_markdown_path.read_text(encoding="utf-8")
    assert exit_code == 1
    assert validation["accepted"] is True
    assert status["accepted"] is True
    assert audit["accepted"] is False
    assert any(check["name"] == "completion audit updated" and check["accepted"] for check in audit["checks"])
    assert any(check["name"] == "completion audit output written" and not check["accepted"] for check in audit["checks"])
    assert str(completion_audit_output_path) in audit["completion_audit_error"]
    assert "completion audit output written" in audit_markdown


def test_hardware_status_writes_next_step_report(tmp_path: Path) -> None:
    probe_path = tmp_path / "hardware_probe.json"
    report_path = tmp_path / "hardware_status.json"
    markdown_path = tmp_path / "hardware_status.md"
    validation_path = tmp_path / "hardware_validation.json"
    evidence_path = tmp_path / "hardware_evidence.md"
    hardware_audit_path = tmp_path / "hardware_completion_audit.json"
    hardware_audit_markdown_path = tmp_path / "hardware_completion_audit.md"
    hardware_completion_path = tmp_path / "hardware_completion_bundle.json"
    hardware_completion_markdown_path = tmp_path / "hardware_completion_bundle.md"
    completion_audit_path = tmp_path / "completion_audit.md"
    completion_audit_output_path = tmp_path / "updated_completion_audit.md"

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
            "--hardware-audit-output",
            str(hardware_audit_path),
            "--hardware-audit-markdown-output",
            str(hardware_audit_markdown_path),
            "--hardware-completion-output",
            str(hardware_completion_path),
            "--hardware-completion-markdown-output",
            str(hardware_completion_markdown_path),
            "--completion-audit",
            str(completion_audit_path),
            "--completion-audit-output",
            str(completion_audit_output_path),
            "--min-accepted-views",
            "9",
            "--min-phase-views",
            "4",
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
    assert report["thresholds"] == {"min_accepted_views": 9, "min_phase_views": 4}
    assert report["inputs"]["status_output"] == str(report_path)
    assert report["inputs"]["status_markdown_output"] == str(markdown_path)
    assert report["inputs"]["hardware_audit_output"] == str(hardware_audit_path)
    assert report["inputs"]["hardware_audit_markdown_output"] == str(hardware_audit_markdown_path)
    assert report["inputs"]["hardware_completion_output"] == str(hardware_completion_path)
    assert report["inputs"]["hardware_completion_markdown_output"] == str(hardware_completion_markdown_path)
    assert report["inputs"]["completion_audit_path"] == str(completion_audit_path)
    assert report["inputs"]["completion_audit_output"] == str(completion_audit_output_path)
    assert report["missing_paths"][0] == str(probe_path)
    assert str(validation_path) in report["missing_paths"]
    assert str(validation_path.with_suffix(".md")) in report["missing_paths"]
    assert str(evidence_path) in report["missing_paths"]
    assert "hardware probe" in report["next_commands"][0]
    assert any("capture phase-gui" in command for command in report["next_commands"])
    assert any("--phase-comparison" in command for command in report["next_commands"])
    assert "--capture-audit" in report["next_commands"][-3]
    assert "--probe-report" in report["next_commands"][-3]
    assert "--validation-output" in report["next_commands"][-3]
    assert "--evidence-output" in report["next_commands"][-3]
    assert f"--status-output {report_path}" in report["next_commands"][-3]
    assert f"--status-markdown-output {markdown_path}" in report["next_commands"][-3]
    assert f"--hardware-audit-output {hardware_audit_path}" in report["next_commands"][-3]
    assert f"--hardware-audit-markdown-output {hardware_audit_markdown_path}" in report["next_commands"][-3]
    assert f"--hardware-completion-output {hardware_completion_path}" in report["next_commands"][-3]
    assert f"--hardware-completion-markdown-output {hardware_completion_markdown_path}" in report["next_commands"][-3]
    assert f"--completion-audit {completion_audit_path}" in report["next_commands"][-3]
    assert f"--completion-audit-output {completion_audit_output_path}" in report["next_commands"][-3]
    assert "--min-accepted-views 9" in report["next_commands"][-3]
    assert "--min-phase-views 4" in report["next_commands"][-3]
    assert "# Hardware Validation Status" in markdown
    assert "capture phase-gui" in markdown
    assert "hardware finalize" in report["next_commands"][-3]
    assert str(evidence_path) in report["next_commands"][-3]
    assert "hardware audit" in report["next_commands"][-2]
    assert f"--status {report_path}" in report["next_commands"][-2]
    assert f"--evidence {evidence_path}" in report["next_commands"][-2]
    assert f"--output {hardware_audit_path}" in report["next_commands"][-2]
    assert f"--markdown-output {hardware_audit_markdown_path}" in report["next_commands"][-2]
    assert f"--completion-audit {completion_audit_path}" in report["next_commands"][-2]
    assert f"--completion-audit-output {completion_audit_output_path}" in report["next_commands"][-2]
    assert "hardware complete" in report["next_commands"][-1]
    assert f"--status {report_path}" in report["next_commands"][-1]
    assert f"--evidence {evidence_path}" in report["next_commands"][-1]
    assert f"--hardware-audit {hardware_audit_path}" in report["next_commands"][-1]
    assert f"--hardware-audit-markdown {hardware_audit_markdown_path}" in report["next_commands"][-1]
    assert f"--completion-audit {completion_audit_output_path}" in report["next_commands"][-1]
    assert f"--output {hardware_completion_path}" in report["next_commands"][-1]
    assert f"--markdown-output {hardware_completion_markdown_path}" in report["next_commands"][-1]
