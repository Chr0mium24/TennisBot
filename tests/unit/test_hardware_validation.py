from __future__ import annotations

from pathlib import Path

from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.diagnostics.hardware_validation import (
    completion_audit_update_result,
    hardware_completion_bundle_markdown,
    hardware_evidence_markdown,
    hardware_status_markdown,
    hardware_status_report,
    hardware_validation_markdown,
    probe_hardware_environment,
    update_completion_audit_markdown,
    validate_hardware_completion_bundle,
    validate_hardware_artifacts,
    validate_final_report_artifacts,
)


def test_update_completion_audit_markdown_marks_real_usb_gate_audit_ready() -> None:
    source = "\n".join(
        [
            "# CameraCalibLab Rebuild Completion Audit",
            "",
            "## Verdict",
            "",
            "The rebuild is substantially implemented, but the full objective is not yet proven complete.",
            "",
            "The remaining blockers for calling the rebuild complete are:",
            "",
            "1. The method-comparison protocol requires local real-data comparisons before migration completion. Current tests cover synthetic, dry-run local capture paths, and injectable OpenCV app loops, but not real USB camera datasets.",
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
        ]
    )

    updated = update_completion_audit_markdown(
        source,
        {
            "accepted": True,
            "status_path": "runs/experiments/hardware_status.json",
            "evidence_path": "runs/experiments/hardware_evidence.md",
        },
    )

    assert "full objective is proven complete" not in updated
    assert "The remaining blocker for calling the rebuild complete is:" in updated
    assert "The final hardware completion bundle must be accepted by `hardware complete`." in updated
    assert "| Real USB camera method comparisons | `hardware audit` accepted status-bound final hardware evidence" in updated
    assert "`hardware complete` must still accept the final bundle" in updated
    assert "| Audit Ready |" in updated
    assert "| Achieved |" not in updated
    assert "The active rebuild goal can be marked complete" in updated


def test_completion_audit_update_result_rejects_missing_audit_source(tmp_path: Path) -> None:
    result, updated = completion_audit_update_result(
        {
            "accepted": True,
            "status": "ready",
            "issue_count": 0,
            "status_path": "runs/experiments/hardware_status.json",
            "evidence_path": "runs/experiments/hardware_evidence.md",
            "checks": [{"name": "hardware evidence is status-bound", "accepted": True, "evidence": "hardware_evidence.md"}],
        },
        tmp_path / "missing_completion_audit.md",
        tmp_path / "updated_completion_audit.md",
    )

    assert updated is None
    assert result["accepted"] is False
    assert result["status"] == "partial"
    assert result["issue_count"] == 1
    assert "missing_completion_audit.md" in result["completion_audit_error"]
    assert any(check["name"] == "completion audit updated" and not check["accepted"] for check in result["checks"])


def test_hardware_completion_bundle_rejects_missing_final_gate(tmp_path: Path) -> None:
    result = validate_hardware_completion_bundle(
        status_path=tmp_path / "hardware_status.json",
        evidence_path=tmp_path / "hardware_evidence.md",
        hardware_audit_path=tmp_path / "hardware_completion_audit.json",
        hardware_audit_markdown_path=tmp_path / "hardware_completion_audit.md",
        completion_audit_path=tmp_path / "completion_audit.md",
    )
    markdown = hardware_completion_bundle_markdown(result)

    assert result["accepted"] is False
    assert any(check["name"] == "hardware completion audit json exists" and not check["accepted"] for check in result["checks"])
    assert any(check["name"] == "completion audit document exists" and not check["accepted"] for check in result["checks"])
    assert "# Hardware Completion Bundle" in markdown
    assert "- accepted: false" in markdown
    assert "cannot be used as final hardware completion evidence" in markdown


def test_hardware_validation_accepts_real_like_artifacts(tmp_path: Path) -> None:
    probe_report_path = tmp_path / "probe.json"
    capture_dir = tmp_path / "capture"
    capture_audit_path = tmp_path / "capture_audit.json"
    calibration_dir = tmp_path / "calibration"
    comparison_dir = tmp_path / "comparison"
    phase_dir = tmp_path / "phase"
    phase_comparison_dir = tmp_path / "phase_comparison"
    capture_dir.mkdir()
    calibration_dir.mkdir()
    comparison_dir.mkdir()
    phase_dir.mkdir()
    phase_comparison_dir.mkdir()
    write_json(
        probe_report_path,
        {
            "status": "ready",
            "accepted": True,
            "video_devices": ["/dev/video0"],
            "display": {"DISPLAY": ":0", "WAYLAND_DISPLAY": ""},
        },
    )
    write_json(
        capture_dir / "manifest.json",
        {"status": "ready", "dry_run": False, "frame_count": 12},
    )
    write_json(
        capture_dir / "session.json",
        {
            "session_id": "hardware_checkerboard_mono",
            "source": "real",
            "frames": [{"view_id": f"view{index:03d}"} for index in range(12)],
        },
    )
    write_json(
        capture_audit_path,
        {
            "session_id": "hardware_checkerboard_mono",
            "status": "ready",
            "missing_frame_count": 0,
            "unreadable_frame_count": 0,
            "frame_set_count": 12,
        },
    )
    write_json(calibration_dir / "manifest.json", {"status": "ready", "session": str(capture_dir)})
    write_json(calibration_dir / "calibration.json", {"status": "ready", "metrics": {"validation_rms_px": 0.42}})
    (calibration_dir / "summary.md").write_text("# Calibration\n", encoding="utf-8")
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
    (comparison_dir / "artifacts").mkdir()
    (comparison_dir / "artifacts" / "ranking.csv").write_text("rank,method\n1,checkerboard.mono.opencv\n", encoding="utf-8")
    (comparison_dir / "artifacts" / "ranking.svg").write_text("<svg></svg>\n", encoding="utf-8")
    write_json(
        phase_dir / "capture_manifest.json",
        {"status": "ready", "session_root": str(phase_dir), "frame_set_count": 3, "phase_frame_count": 2},
    )
    write_json(
        phase_dir / "session.json",
        {
            "session_id": "hardware_phase_session",
            "source": "real",
            "frames": [
                {
                    "view_id": f"phase_view{index:03d}",
                    "frame_role": "phase_sequence",
                    "frame_paths": [f"frames/view{index:03d}/frame000.png", f"frames/view{index:03d}/frame001.png"],
                }
                for index in range(3)
            ],
        },
    )
    write_json(phase_comparison_dir / "manifest.json", {"status": "ready"})
    write_json(
        phase_comparison_dir / "result.json",
        {
            "status": "ready",
            "dataset": {"source": "real", "session": str(phase_dir)},
            "methods": ["phase.mono.reprojection.strict", "phase.mono.reprojection.relaxed"],
            "rankings": [
                {"rank": 1, "method": "phase.mono.reprojection.strict", "score": 0.2},
                {"rank": 2, "method": "phase.mono.reprojection.relaxed", "score": 0.3},
            ],
        },
    )
    (phase_comparison_dir / "review.html").write_text("<!doctype html>\n", encoding="utf-8")
    write_json(phase_comparison_dir / "prediction.json", {"status": "ready"})
    (phase_comparison_dir / "artifacts").mkdir()
    (phase_comparison_dir / "artifacts" / "ranking.csv").write_text("rank,method\n1,phase.mono.reprojection.strict\n", encoding="utf-8")
    (phase_comparison_dir / "artifacts" / "ranking.svg").write_text("<svg></svg>\n", encoding="utf-8")

    result = validate_hardware_artifacts(
        capture_dir,
        calibration_dir,
        comparison_dir,
        phase_dir,
        phase_comparison_dir=phase_comparison_dir,
        capture_audit_path=capture_audit_path,
        probe_report_path=probe_report_path,
    )

    assert result["accepted"] is True
    assert result["issue_count"] == 0
    assert any(check["name"] == "phase comparison has rankings" for check in result["checks"])
    assert any(check["name"] == "phase comparison includes method phase.mono.reprojection.relaxed" and check["accepted"] for check in result["checks"])
    assert any(check["name"] == "phase comparison ranks method phase.mono.reprojection.relaxed" and check["accepted"] for check in result["checks"])
    assert any(check["name"] == "probe accepted hardware environment" and check["accepted"] for check in result["checks"])
    assert any(check["name"] == "phase source is real" and check["accepted"] for check in result["checks"])
    assert any(check["name"] == "phase capture records enough views" and check["accepted"] for check in result["checks"])
    assert any(check["name"] == "capture audit status is ready" for check in result["checks"])
    assert any(check["name"] == "capture audit session matches capture" and check["accepted"] for check in result["checks"])
    assert any(check["name"] == "calibration session matches capture" and check["accepted"] for check in result["checks"])
    assert any(check["name"] == "comparison session matches capture" and check["accepted"] for check in result["checks"])
    assert any(check["name"] == "phase comparison session matches capture" and check["accepted"] for check in result["checks"])


def test_hardware_validation_rejects_mismatched_session_artifacts(tmp_path: Path) -> None:
    capture_dir = tmp_path / "capture"
    calibration_dir = tmp_path / "calibration"
    comparison_dir = tmp_path / "comparison"
    capture_dir.mkdir()
    calibration_dir.mkdir()
    comparison_dir.mkdir()
    write_json(capture_dir / "manifest.json", {"status": "ready", "dry_run": False, "frame_count": 2})
    write_json(capture_dir / "session.json", {"source": "real", "frames": [{"view_id": "view000"}, {"view_id": "view001"}]})
    write_json(calibration_dir / "manifest.json", {"status": "ready", "session": str(tmp_path / "other_capture")})
    write_json(calibration_dir / "calibration.json", {"status": "ready", "metrics": {"validation_rms_px": 0.42}})
    (calibration_dir / "summary.md").write_text("# Calibration\n", encoding="utf-8")
    write_json(comparison_dir / "manifest.json", {"status": "ready"})
    write_json(
        comparison_dir / "result.json",
        {
            "status": "ready",
            "dataset": {"source": "real", "session": str(tmp_path / "other_capture")},
            "rankings": [{"rank": 1, "method": "checkerboard.mono.opencv", "score": 0.42}],
        },
    )
    (comparison_dir / "review.html").write_text("<!doctype html>\n", encoding="utf-8")
    write_json(comparison_dir / "prediction.json", {"status": "ready"})
    (comparison_dir / "artifacts").mkdir()
    (comparison_dir / "artifacts" / "ranking.csv").write_text("rank,method\n1,checkerboard.mono.opencv\n", encoding="utf-8")
    (comparison_dir / "artifacts" / "ranking.svg").write_text("<svg></svg>\n", encoding="utf-8")

    result = validate_hardware_artifacts(capture_dir, calibration_dir=calibration_dir, comparison_dir=comparison_dir, min_accepted_views=2)

    assert result["accepted"] is False
    assert any(check["name"] == "calibration session matches capture" and not check["accepted"] for check in result["checks"])
    assert any(check["name"] == "comparison session matches capture" and not check["accepted"] for check in result["checks"])


def test_hardware_validation_rejects_mismatched_capture_audit(tmp_path: Path) -> None:
    capture_dir = tmp_path / "capture"
    audit_path = tmp_path / "audit.json"
    capture_dir.mkdir()
    write_json(capture_dir / "manifest.json", {"status": "ready", "dry_run": False, "frame_count": 2})
    write_json(
        capture_dir / "session.json",
        {"session_id": "expected_session", "source": "real", "frames": [{"view_id": "view000"}, {"view_id": "view001"}]},
    )
    write_json(
        audit_path,
        {
            "session_id": "other_session",
            "status": "ready",
            "missing_frame_count": 0,
            "unreadable_frame_count": 0,
            "frame_set_count": 2,
        },
    )

    result = validate_hardware_artifacts(capture_dir, capture_audit_path=audit_path, min_accepted_views=2)

    assert result["accepted"] is False
    assert any(check["name"] == "capture audit session matches capture" and not check["accepted"] for check in result["checks"])


def test_hardware_validation_rejects_incomplete_phase_capture(tmp_path: Path) -> None:
    capture_dir = tmp_path / "capture"
    phase_dir = tmp_path / "phase"
    capture_dir.mkdir()
    phase_dir.mkdir()
    write_json(capture_dir / "manifest.json", {"status": "ready", "dry_run": False, "frame_count": 2})
    write_json(capture_dir / "session.json", {"session_id": "capture", "source": "real", "frames": [{"view_id": "view000"}, {"view_id": "view001"}]})
    write_json(phase_dir / "capture_manifest.json", {"status": "ready", "session_root": str(phase_dir), "frame_set_count": 1, "phase_frame_count": 3})
    write_json(
        phase_dir / "session.json",
        {
            "session_id": "phase",
            "source": "real",
            "frames": [
                {
                    "view_id": "phase_view000",
                    "frame_role": "phase_sequence",
                    "frame_paths": ["frames/view000/frame000.png", "frames/view000/frame001.png"],
                }
            ],
        },
    )

    result = validate_hardware_artifacts(capture_dir, phase_dir=phase_dir, min_accepted_views=2, min_phase_views=3)

    assert result["accepted"] is False
    assert any(check["name"] == "phase capture records enough views" and not check["accepted"] for check in result["checks"])
    assert any(check["name"] == "phase sequences have complete frame count" and not check["accepted"] for check in result["checks"])


def test_hardware_validation_rejects_phase_comparison_missing_relaxed_method(tmp_path: Path) -> None:
    capture_dir = tmp_path / "capture"
    phase_dir = tmp_path / "phase"
    phase_comparison_dir = tmp_path / "phase_comparison"
    capture_dir.mkdir()
    phase_dir.mkdir()
    phase_comparison_dir.mkdir()
    write_json(capture_dir / "manifest.json", {"status": "ready", "dry_run": False, "frame_count": 2})
    write_json(capture_dir / "session.json", {"session_id": "capture", "source": "real", "frames": [{"view_id": "view000"}, {"view_id": "view001"}]})
    write_json(phase_dir / "capture_manifest.json", {"status": "ready", "session_root": str(phase_dir), "frame_set_count": 3, "phase_frame_count": 2})
    write_json(
        phase_dir / "session.json",
        {
            "session_id": "phase",
            "source": "real",
            "frames": [
                {
                    "view_id": f"phase_view{index:03d}",
                    "frame_role": "phase_sequence",
                    "frame_paths": [f"frames/view{index:03d}/frame000.png", f"frames/view{index:03d}/frame001.png"],
                }
                for index in range(3)
            ],
        },
    )
    write_json(phase_comparison_dir / "manifest.json", {"status": "ready"})
    write_json(
        phase_comparison_dir / "result.json",
        {
            "status": "ready",
            "dataset": {"source": "real", "session": str(phase_dir)},
            "methods": ["phase.mono.reprojection.strict"],
            "rankings": [{"rank": 1, "method": "phase.mono.reprojection.strict", "score": 0.2}],
        },
    )
    (phase_comparison_dir / "review.html").write_text("<!doctype html>\n", encoding="utf-8")
    write_json(phase_comparison_dir / "prediction.json", {"status": "ready"})
    (phase_comparison_dir / "artifacts").mkdir()
    (phase_comparison_dir / "artifacts" / "ranking.csv").write_text("rank,method\n1,phase.mono.reprojection.strict\n", encoding="utf-8")
    (phase_comparison_dir / "artifacts" / "ranking.svg").write_text("<svg></svg>\n", encoding="utf-8")

    result = validate_hardware_artifacts(
        capture_dir,
        phase_dir=phase_dir,
        phase_comparison_dir=phase_comparison_dir,
        min_accepted_views=2,
        min_phase_views=3,
    )

    assert result["accepted"] is False
    assert any(
        check["name"] == "phase comparison includes method phase.mono.reprojection.relaxed" and not check["accepted"]
        for check in result["checks"]
    )
    assert any(
        check["name"] == "phase comparison ranks method phase.mono.reprojection.relaxed" and not check["accepted"]
        for check in result["checks"]
    )


def test_hardware_validation_rejects_dry_run_capture(tmp_path: Path) -> None:
    capture_dir = tmp_path / "capture"
    capture_dir.mkdir()
    write_json(capture_dir / "manifest.json", {"status": "ready", "dry_run": True, "frame_count": 12})
    write_json(capture_dir / "session.json", {"source": "synthetic", "frames": []})

    result = validate_hardware_artifacts(capture_dir)

    assert result["accepted"] is False
    assert any(check["name"] == "capture is not dry-run" and not check["accepted"] for check in result["checks"])


def test_hardware_validation_rejects_partial_probe_report(tmp_path: Path) -> None:
    probe_report_path = tmp_path / "probe.json"
    capture_dir = tmp_path / "capture"
    capture_dir.mkdir()
    write_json(probe_report_path, {"status": "partial", "accepted": False, "video_devices": [], "display": {}})
    write_json(capture_dir / "manifest.json", {"status": "ready", "dry_run": False, "frame_count": 2})
    write_json(capture_dir / "session.json", {"session_id": "capture", "source": "real", "frames": [{"view_id": "view000"}, {"view_id": "view001"}]})

    result = validate_hardware_artifacts(capture_dir, probe_report_path=probe_report_path, min_accepted_views=2)

    assert result["accepted"] is False
    assert any(check["name"] == "probe accepted hardware environment" and not check["accepted"] for check in result["checks"])
    assert any(check["name"] == "probe recorded video devices" and not check["accepted"] for check in result["checks"])


def test_hardware_probe_reports_non_invasive_readiness(tmp_path: Path) -> None:
    video0 = tmp_path / "video0"
    video0.touch()

    result = probe_hardware_environment(video_paths=[video0], env={"DISPLAY": ":0"})

    assert result["accepted"] is True
    assert result["video_devices"] == [str(video0)]
    assert "does not open the camera" in result["notes"][0]


def test_hardware_probe_rejects_missing_display_and_video() -> None:
    result = probe_hardware_environment(video_paths=[], env={})

    assert result["accepted"] is False
    assert result["issue_count"] == 2


def test_hardware_status_reports_next_commands_when_artifacts_missing(tmp_path: Path) -> None:
    video0 = tmp_path / "video0"
    video0.touch()

    result = hardware_status_report(
        probe_report_path=tmp_path / "probe.json",
        capture_dir=tmp_path / "capture",
        capture_audit_path=tmp_path / "capture_audit.json",
        calibration_dir=tmp_path / "calibration",
        comparison_dir=tmp_path / "comparison",
        phase_dir=tmp_path / "phase",
        phase_comparison_dir=tmp_path / "phase_comparison",
        validation_output=tmp_path / "hardware_validation.json",
        evidence_output=tmp_path / "hardware_evidence.md",
        status_output=tmp_path / "custom_status.json",
        status_markdown_output=tmp_path / "custom_status.md",
        hardware_audit_output=tmp_path / "hardware_completion_audit.json",
        hardware_audit_markdown_output=tmp_path / "hardware_completion_audit.md",
        hardware_completion_output=tmp_path / "hardware_completion_bundle.json",
        hardware_completion_markdown_output=tmp_path / "hardware_completion_bundle.md",
        completion_audit_path=tmp_path / "completion_audit.md",
        completion_audit_output=tmp_path / "updated_completion_audit.md",
        min_accepted_views=9,
        min_phase_views=4,
        video_paths=[video0],
        env={"DISPLAY": ":0"},
    )

    assert result["accepted"] is False
    assert result["probe"]["accepted"] is True
    assert result["thresholds"] == {"min_accepted_views": 9, "min_phase_views": 4}
    assert result["inputs"]["capture_dir"] == str(tmp_path / "capture")
    assert result["inputs"]["status_output"] == str(tmp_path / "custom_status.json")
    assert result["inputs"]["hardware_audit_output"] == str(tmp_path / "hardware_completion_audit.json")
    assert result["inputs"]["hardware_completion_output"] == str(tmp_path / "hardware_completion_bundle.json")
    assert result["inputs"]["completion_audit_output"] == str(tmp_path / "updated_completion_audit.md")
    assert result["missing_paths"]
    assert any(check["name"] == "capture manifest exists" and not check["accepted"] for check in result["validation"]["checks"])
    assert any("capture passive-gui" in command for command in result["next_commands"])
    assert any("hardware probe" in command for command in result["next_commands"])
    assert any("capture phase-gui" in command for command in result["next_commands"])
    assert any("phase.mono.reprojection.strict,phase.mono.reprojection.relaxed" in command for command in result["next_commands"])
    assert str(tmp_path / "hardware_validation.json") in result["missing_paths"]
    assert str(tmp_path / "hardware_validation.md") in result["missing_paths"]
    assert str(tmp_path / "hardware_evidence.md") in result["missing_paths"]
    assert "hardware finalize" in result["next_commands"][-3]
    assert "--capture-audit" in result["next_commands"][-3]
    assert "--validation-output" in result["next_commands"][-3]
    assert "--evidence-output" in result["next_commands"][-3]
    assert "--status-output" in result["next_commands"][-3]
    assert str(tmp_path / "custom_status.json") in result["next_commands"][-3]
    assert str(tmp_path / "custom_status.md") in result["next_commands"][-3]
    assert f"--hardware-audit-output {tmp_path / 'hardware_completion_audit.json'}" in result["next_commands"][-3]
    assert f"--hardware-audit-markdown-output {tmp_path / 'hardware_completion_audit.md'}" in result["next_commands"][-3]
    assert f"--hardware-completion-output {tmp_path / 'hardware_completion_bundle.json'}" in result["next_commands"][-3]
    assert f"--hardware-completion-markdown-output {tmp_path / 'hardware_completion_bundle.md'}" in result["next_commands"][-3]
    assert f"--completion-audit {tmp_path / 'completion_audit.md'}" in result["next_commands"][-3]
    assert f"--completion-audit-output {tmp_path / 'updated_completion_audit.md'}" in result["next_commands"][-3]
    assert "--min-accepted-views 9" in result["next_commands"][-3]
    assert "--min-phase-views 4" in result["next_commands"][-3]
    assert "hardware audit" in result["next_commands"][-2]
    assert f"--status {tmp_path / 'custom_status.json'}" in result["next_commands"][-2]
    assert f"--evidence {tmp_path / 'hardware_evidence.md'}" in result["next_commands"][-2]
    assert f"--output {tmp_path / 'hardware_completion_audit.json'}" in result["next_commands"][-2]
    assert f"--completion-audit {tmp_path / 'completion_audit.md'}" in result["next_commands"][-2]
    assert f"--completion-audit-output {tmp_path / 'updated_completion_audit.md'}" in result["next_commands"][-2]
    assert "hardware complete" in result["next_commands"][-1]
    assert f"--status {tmp_path / 'custom_status.json'}" in result["next_commands"][-1]
    assert f"--evidence {tmp_path / 'hardware_evidence.md'}" in result["next_commands"][-1]
    assert f"--hardware-audit {tmp_path / 'hardware_completion_audit.json'}" in result["next_commands"][-1]
    assert f"--hardware-audit-markdown {tmp_path / 'hardware_completion_audit.md'}" in result["next_commands"][-1]
    assert f"--completion-audit {tmp_path / 'updated_completion_audit.md'}" in result["next_commands"][-1]
    assert f"--output {tmp_path / 'hardware_completion_bundle.json'}" in result["next_commands"][-1]
    assert f"--markdown-output {tmp_path / 'hardware_completion_bundle.md'}" in result["next_commands"][-1]
    assert any(check["name"] == "final validation json exists" and not check["accepted"] for check in result["final_report_checks"])


def test_final_report_artifacts_accept_matching_saved_evidence(tmp_path: Path) -> None:
    validation_path = tmp_path / "hardware_validation.json"
    evidence_path = tmp_path / "hardware_evidence.md"
    result = {
        "schema_version": 1,
        "accepted": True,
        "status": "ready",
        "capture_dir": "captures/local/hardware_checkerboard_mono",
        "checks": [{"name": "capture is not dry-run", "accepted": True, "evidence": False}],
        "issue_count": 0,
    }
    write_json(validation_path, result)
    validation_path.with_suffix(".md").write_text(hardware_validation_markdown(result), encoding="utf-8")
    evidence_path.write_text(hardware_evidence_markdown(result, validation_path=validation_path), encoding="utf-8")

    checks = validate_final_report_artifacts(validation_path, evidence_path, result)

    assert all(check["accepted"] for check in checks)


def test_final_report_artifacts_reject_stale_evidence_markdown(tmp_path: Path) -> None:
    validation_path = tmp_path / "hardware_validation.json"
    evidence_path = tmp_path / "hardware_evidence.md"
    result = {
        "schema_version": 1,
        "accepted": True,
        "status": "ready",
        "capture_dir": "captures/local/hardware_checkerboard_mono",
        "checks": [{"name": "capture is not dry-run", "accepted": True, "evidence": False}],
        "issue_count": 0,
    }
    write_json(validation_path, result)
    validation_path.with_suffix(".md").write_text(hardware_validation_markdown(result), encoding="utf-8")
    evidence_path.write_text("# Old Hardware Evidence\n", encoding="utf-8")

    checks = validate_final_report_artifacts(validation_path, evidence_path, result)

    assert any(check["name"] == "final evidence markdown matches current artifacts" and not check["accepted"] for check in checks)


def test_final_report_artifacts_accept_status_bound_evidence_markdown(tmp_path: Path) -> None:
    validation_path = tmp_path / "hardware_validation.json"
    evidence_path = tmp_path / "hardware_evidence.md"
    status_path = tmp_path / "hardware_status.json"
    result = {
        "schema_version": 1,
        "accepted": True,
        "status": "ready",
        "capture_dir": "captures/local/hardware_checkerboard_mono",
        "checks": [{"name": "capture is not dry-run", "accepted": True, "evidence": False}],
        "issue_count": 0,
    }
    status = {"accepted": True, "status": "ready", "validation": result}
    write_json(validation_path, result)
    write_json(status_path, status)
    validation_path.with_suffix(".md").write_text(hardware_validation_markdown(result), encoding="utf-8")
    evidence_path.write_text(
        hardware_evidence_markdown(result, validation_path=validation_path, status_result=status, status_path=status_path),
        encoding="utf-8",
    )

    checks = validate_final_report_artifacts(validation_path, evidence_path, result, status_output=status_path)

    assert all(check["accepted"] for check in checks)


def test_final_report_artifacts_reject_status_bound_evidence_when_status_not_accepted(tmp_path: Path) -> None:
    validation_path = tmp_path / "hardware_validation.json"
    evidence_path = tmp_path / "hardware_evidence.md"
    status_path = tmp_path / "hardware_status.json"
    result = {
        "schema_version": 1,
        "accepted": True,
        "status": "ready",
        "capture_dir": "captures/local/hardware_checkerboard_mono",
        "checks": [{"name": "capture is not dry-run", "accepted": True, "evidence": False}],
        "issue_count": 0,
    }
    status = {"accepted": False, "status": "partial"}
    write_json(validation_path, result)
    write_json(status_path, status)
    validation_path.with_suffix(".md").write_text(hardware_validation_markdown(result), encoding="utf-8")
    evidence_path.write_text(
        hardware_evidence_markdown(result, validation_path=validation_path, status_result=status, status_path=status_path),
        encoding="utf-8",
    )

    checks = validate_final_report_artifacts(validation_path, evidence_path, result, status_output=status_path)

    assert any(check["name"] == "final evidence markdown matches current artifacts" and not check["accepted"] for check in checks)


def test_final_report_artifacts_reject_status_bound_evidence_when_status_is_stale(tmp_path: Path) -> None:
    validation_path = tmp_path / "hardware_validation.json"
    evidence_path = tmp_path / "hardware_evidence.md"
    status_path = tmp_path / "hardware_status.json"
    result = {
        "schema_version": 1,
        "accepted": True,
        "status": "ready",
        "capture_dir": "captures/local/hardware_checkerboard_mono",
        "checks": [{"name": "capture is not dry-run", "accepted": True, "evidence": False}],
        "issue_count": 0,
    }
    stale_status = {"accepted": True, "status": "ready", "validation": {**result, "issue_count": 99}}
    write_json(validation_path, result)
    write_json(status_path, stale_status)
    validation_path.with_suffix(".md").write_text(hardware_validation_markdown(result), encoding="utf-8")
    evidence_path.write_text(
        hardware_evidence_markdown(result, validation_path=validation_path, status_result=stale_status, status_path=status_path),
        encoding="utf-8",
    )

    checks = validate_final_report_artifacts(validation_path, evidence_path, result, status_output=status_path)

    assert any(check["name"] == "final evidence markdown matches current artifacts" and not check["accepted"] for check in checks)


def test_hardware_status_markdown_summarizes_missing_artifacts(tmp_path: Path) -> None:
    result = hardware_status_report(
        probe_report_path=tmp_path / "probe.json",
        capture_dir=tmp_path / "capture",
        capture_audit_path=tmp_path / "capture_audit.json",
        calibration_dir=tmp_path / "calibration",
        comparison_dir=tmp_path / "comparison",
        phase_dir=tmp_path / "phase",
        phase_comparison_dir=tmp_path / "phase_comparison",
        validation_output=tmp_path / "hardware_validation.json",
        evidence_output=tmp_path / "hardware_evidence.md",
        video_paths=[],
        env={},
    )

    markdown = hardware_status_markdown(result)

    assert "# Hardware Validation Status" in markdown
    assert "`" + str(tmp_path / "phase" / "capture_manifest.json") + "`" in markdown
    assert "capture phase-gui" in markdown
    assert "hardware finalize" in markdown
    assert "## Inputs" in markdown
    assert "capture_dir" in markdown
    assert "hardware_validation.json" in markdown
    assert "## Final Report Check Evidence" in markdown
    assert "fail - final validation json exists" in markdown
    assert "min_accepted_views" in markdown
    assert "min_phase_views" in markdown
    assert "display environment exists" in markdown


def test_hardware_validation_markdown_summarizes_failed_checks(tmp_path: Path) -> None:
    capture_dir = tmp_path / "capture"
    capture_dir.mkdir()
    write_json(capture_dir / "manifest.json", {"status": "ready", "dry_run": True, "frame_count": 1})
    write_json(capture_dir / "session.json", {"source": "synthetic", "frames": []})

    result = validate_hardware_artifacts(capture_dir, min_accepted_views=2)
    markdown = hardware_validation_markdown(result)

    assert "# Hardware Validation Result" in markdown
    assert "capture is not dry-run" in markdown
    assert "capture has enough views" in markdown
    assert str(capture_dir) in markdown


def test_hardware_validation_markdown_keeps_accepted_evidence(tmp_path: Path) -> None:
    capture_dir = tmp_path / "capture"
    capture_dir.mkdir()
    write_json(capture_dir / "manifest.json", {"status": "ready", "dry_run": False, "frame_count": 2})
    write_json(capture_dir / "session.json", {"source": "real", "frames": [{"view_id": "view000"}, {"view_id": "view001"}]})

    result = validate_hardware_artifacts(capture_dir, min_accepted_views=2)
    markdown = hardware_validation_markdown(result)

    assert result["accepted"] is True
    assert "## Check Evidence" in markdown
    assert "pass - capture is not dry-run: `false`" in markdown
    assert "pass - capture source is real: `\"real\"`" in markdown


def test_hardware_evidence_markdown_requires_status_binding_before_completion(tmp_path: Path) -> None:
    result = {
        "accepted": True,
        "status": "ready",
        "issue_count": 0,
        "probe_report_path": "runs/experiments/hardware_probe.json",
        "capture_dir": "captures/local/hardware_checkerboard_mono",
        "checks": [
            {"name": "probe accepted hardware environment", "accepted": True, "evidence": True},
            {"name": "capture is not dry-run", "accepted": True, "evidence": False},
            {"name": "phase comparison ranks method phase.mono.reprojection.relaxed", "accepted": True, "evidence": ["phase.mono.reprojection.relaxed"]},
        ],
    }

    markdown = hardware_evidence_markdown(result, validation_path=tmp_path / "hardware_validation.json")

    assert "# Hardware Validation Evidence" in markdown
    assert "- accepted: true" in markdown
    assert "final status is not bound" in markdown
    assert "## Completion Audit Snippet" in markdown
    assert "| Real USB camera method comparisons |" in markdown
    assert "| Incomplete |" in markdown
    assert "| Achieved |" not in markdown
    assert "hardware complete" in markdown
    assert "probe accepted hardware environment" in markdown
    assert "phase comparison ranks method phase.mono.reprojection.relaxed" in markdown


def test_hardware_evidence_markdown_summarizes_status_bound_completion_gate(tmp_path: Path) -> None:
    result = {
        "accepted": True,
        "status": "ready",
        "issue_count": 0,
        "probe_report_path": "runs/experiments/hardware_probe.json",
        "capture_dir": "captures/local/hardware_checkerboard_mono",
        "checks": [
            {"name": "probe accepted hardware environment", "accepted": True, "evidence": True},
            {"name": "capture is not dry-run", "accepted": True, "evidence": False},
            {"name": "phase comparison ranks method phase.mono.reprojection.relaxed", "accepted": True, "evidence": ["phase.mono.reprojection.relaxed"]},
        ],
    }
    status_result = {"accepted": True, "status": "ready"}

    markdown = hardware_evidence_markdown(
        result,
        validation_path=tmp_path / "hardware_validation.json",
        status_result=status_result,
        status_path=tmp_path / "hardware_status.json",
    )

    assert "# Hardware Validation Evidence" in markdown
    assert "- accepted: true" in markdown
    assert "- final_status_accepted: true" in markdown
    assert "status-bound evidence" in markdown
    assert "## Completion Audit Snippet" in markdown
    assert "| Real USB camera method comparisons |" in markdown
    assert "| Audit Ready |" in markdown
    assert "hardware complete" in markdown
    assert "probe accepted hardware environment" in markdown
    assert "phase comparison ranks method phase.mono.reprojection.relaxed" in markdown


def test_hardware_evidence_markdown_keeps_incomplete_audit_row_when_rejected(tmp_path: Path) -> None:
    result = {
        "accepted": False,
        "status": "partial",
        "issue_count": 1,
        "capture_dir": "captures/local/hardware_checkerboard_mono",
        "checks": [{"name": "capture is not dry-run", "accepted": False, "evidence": True}],
    }

    markdown = hardware_evidence_markdown(result, validation_path=tmp_path / "hardware_validation.json")

    assert "do not mark the real USB-camera gate complete" in markdown
    assert "## Completion Audit Snippet" in markdown
    assert "| Real USB camera method comparisons |" in markdown
    assert "| Incomplete |" in markdown
    assert "hardware finalize" in markdown
    assert "hardware audit" in markdown
    assert "hardware complete" in markdown


def test_hardware_evidence_markdown_requires_accepted_status_for_audit_snippet(tmp_path: Path) -> None:
    result = {
        "accepted": True,
        "status": "ready",
        "issue_count": 0,
        "capture_dir": "captures/local/hardware_checkerboard_mono",
        "checks": [{"name": "capture is not dry-run", "accepted": True, "evidence": False}],
    }
    status_result = {"accepted": False, "status": "partial"}

    markdown = hardware_evidence_markdown(
        result,
        validation_path=tmp_path / "hardware_validation.json",
        status_result=status_result,
        status_path=tmp_path / "hardware_status.json",
    )

    assert "- accepted: true" in markdown
    assert "- final_status_accepted: false" in markdown
    assert "final status is not accepted" in markdown
    assert "| Incomplete |" in markdown
    assert "| Achieved |" not in markdown
