from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

REQUIRED_PHASE_METHODS = ("phase.mono.reprojection.strict", "phase.mono.reprojection.relaxed")
REAL_USB_COMPLETION_ROW_PREFIX = "| Real USB camera method comparisons |"


def validate_hardware_artifacts(
    capture_dir: Path,
    calibration_dir: Path | None = None,
    comparison_dir: Path | None = None,
    phase_dir: Path | None = None,
    min_accepted_views: int = 10,
    min_phase_views: int = 3,
    phase_comparison_dir: Path | None = None,
    capture_audit_path: Path | None = None,
    probe_report_path: Path | None = None,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    if probe_report_path is not None:
        checks.extend(validate_probe_report(probe_report_path))
    expected_capture_session_id = capture_session_id(capture_dir)
    checks.extend(validate_capture_dir(capture_dir, min_accepted_views=min_accepted_views))
    if capture_audit_path is not None:
        checks.extend(
            validate_capture_audit(
                capture_audit_path,
                min_accepted_views=min_accepted_views,
                expected_session_id=expected_capture_session_id,
            )
        )
    if calibration_dir is not None:
        checks.extend(validate_calibration_dir(calibration_dir, expected_session=capture_dir))
    if comparison_dir is not None:
        checks.extend(validate_comparison_dir(comparison_dir, expected_session=capture_dir))
    if phase_dir is not None:
        checks.extend(validate_phase_dir(phase_dir, min_phase_views=min_phase_views))
    if phase_comparison_dir is not None:
        checks.extend(
            prefixed_checks(
                "phase ",
                validate_comparison_dir(
                    phase_comparison_dir,
                    expected_session=phase_dir,
                    required_methods=REQUIRED_PHASE_METHODS,
                ),
            )
        )
    accepted = all(check["accepted"] for check in checks)
    return {
        "schema_version": 1,
        "accepted": accepted,
        "status": "ready" if accepted else "partial",
        "probe_report_path": str(probe_report_path) if probe_report_path else None,
        "capture_dir": str(capture_dir),
        "capture_audit_path": str(capture_audit_path) if capture_audit_path else None,
        "calibration_dir": str(calibration_dir) if calibration_dir else None,
        "comparison_dir": str(comparison_dir) if comparison_dir else None,
        "phase_dir": str(phase_dir) if phase_dir else None,
        "phase_comparison_dir": str(phase_comparison_dir) if phase_comparison_dir else None,
        "checks": checks,
        "issue_count": sum(1 for check in checks if not check["accepted"]),
    }


def probe_hardware_environment(
    video_paths: list[Path] | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    environment = os.environ if env is None else env
    paths = sorted(video_paths if video_paths is not None else Path("/dev").glob("video*"))
    video_devices = [str(path) for path in paths]
    display = environment.get("DISPLAY", "")
    wayland_display = environment.get("WAYLAND_DISPLAY", "")
    checks = [
        check("video device nodes exist", bool(video_devices), video_devices),
        check("display environment exists", bool(display or wayland_display), {"DISPLAY": display, "WAYLAND_DISPLAY": wayland_display}),
    ]
    accepted = all(item["accepted"] for item in checks)
    return {
        "schema_version": 1,
        "accepted": accepted,
        "status": "ready" if accepted else "partial",
        "video_devices": video_devices,
        "display": {"DISPLAY": display, "WAYLAND_DISPLAY": wayland_display},
        "checks": checks,
        "issue_count": sum(1 for item in checks if not item["accepted"]),
        "notes": [
            "probe is non-invasive: it does not open the camera or read frames",
            "run hardware validate after real capture/calibration/comparison artifacts are saved",
        ],
    }


def hardware_status_report(
    probe_report_path: Path = Path("runs/experiments/hardware_probe.json"),
    capture_dir: Path = Path("captures/local/hardware_checkerboard_mono"),
    capture_audit_path: Path = Path("runs/experiments/hardware_checkerboard_mono_audit.json"),
    calibration_dir: Path = Path("runs/calibrations/hardware_checkerboard_mono"),
    comparison_dir: Path = Path("runs/experiments/hardware_mono_method_compare"),
    phase_dir: Path = Path("captures/local/hardware_phase_session"),
    phase_comparison_dir: Path = Path("runs/experiments/hardware_phase_gate_compare"),
    validation_output: Path = Path("runs/experiments/hardware_validation.json"),
    evidence_output: Path = Path("runs/experiments/hardware_evidence.md"),
    status_output: Path = Path("runs/experiments/hardware_status.json"),
    status_markdown_output: Path = Path("runs/experiments/hardware_status.md"),
    hardware_audit_output: Path = Path("runs/experiments/hardware_completion_audit.json"),
    hardware_audit_markdown_output: Path = Path("runs/experiments/hardware_completion_audit.md"),
    hardware_completion_output: Path = Path("runs/experiments/hardware_completion_bundle.json"),
    hardware_completion_markdown_output: Path = Path("runs/experiments/hardware_completion_bundle.md"),
    completion_audit_path: Path = Path("docs/completion_audit_20260611.md"),
    completion_audit_output: Path = Path("docs/completion_audit_20260611.md"),
    min_accepted_views: int = 10,
    min_phase_views: int = 3,
    video_paths: list[Path] | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    probe = probe_hardware_environment(video_paths=video_paths, env=env)
    validation = validate_hardware_artifacts(
        probe_report_path=probe_report_path,
        capture_dir=capture_dir,
        capture_audit_path=capture_audit_path,
        calibration_dir=calibration_dir,
        comparison_dir=comparison_dir,
        phase_dir=phase_dir,
        phase_comparison_dir=phase_comparison_dir,
        min_accepted_views=min_accepted_views,
        min_phase_views=min_phase_views,
    )
    missing = missing_hardware_paths(
        probe_report_path,
        capture_dir,
        capture_audit_path,
        calibration_dir,
        comparison_dir,
        phase_dir,
        phase_comparison_dir,
        validation_output,
        evidence_output,
    )
    final_report_checks = validate_final_report_artifacts(validation_output, evidence_output, validation, status_output=status_output)
    final_reports_accepted = all(item["accepted"] for item in final_report_checks)
    accepted = bool(probe["accepted"] and validation["accepted"] and final_reports_accepted)
    audit_command = hardware_audit_command(
        status_output=status_output,
        evidence_output=evidence_output,
        hardware_audit_output=hardware_audit_output,
        hardware_audit_markdown_output=hardware_audit_markdown_output,
        completion_audit_path=completion_audit_path,
        completion_audit_output=completion_audit_output,
    )
    completion_command = hardware_complete_command(
        status_output=status_output,
        evidence_output=evidence_output,
        hardware_audit_output=hardware_audit_output,
        hardware_audit_markdown_output=hardware_audit_markdown_output,
        completion_audit_path=completion_audit_output,
        hardware_completion_output=hardware_completion_output,
        hardware_completion_markdown_output=hardware_completion_markdown_output,
    )
    next_commands = (
        [audit_command, completion_command]
        if accepted
        else hardware_next_commands(
            probe_report_path=probe_report_path,
            capture_dir=capture_dir,
            capture_audit_path=capture_audit_path,
            calibration_dir=calibration_dir,
            comparison_dir=comparison_dir,
            phase_dir=phase_dir,
            phase_comparison_dir=phase_comparison_dir,
            validation_output=validation_output,
            evidence_output=evidence_output,
            status_output=status_output,
            status_markdown_output=status_markdown_output,
            hardware_audit_output=hardware_audit_output,
            hardware_audit_markdown_output=hardware_audit_markdown_output,
            hardware_completion_output=hardware_completion_output,
            hardware_completion_markdown_output=hardware_completion_markdown_output,
            completion_audit_path=completion_audit_path,
            completion_audit_output=completion_audit_output,
            min_accepted_views=min_accepted_views,
            min_phase_views=min_phase_views,
        )
    )
    return {
        "schema_version": 1,
        "accepted": accepted,
        "status": "ready" if accepted else "partial",
        "inputs": {
            "probe_report_path": str(probe_report_path),
            "capture_dir": str(capture_dir),
            "capture_audit_path": str(capture_audit_path),
            "calibration_dir": str(calibration_dir),
            "comparison_dir": str(comparison_dir),
            "phase_dir": str(phase_dir),
            "phase_comparison_dir": str(phase_comparison_dir),
            "validation_output": str(validation_output),
            "evidence_output": str(evidence_output),
            "status_output": str(status_output),
            "status_markdown_output": str(status_markdown_output),
            "hardware_audit_output": str(hardware_audit_output),
            "hardware_audit_markdown_output": str(hardware_audit_markdown_output),
            "hardware_completion_output": str(hardware_completion_output),
            "hardware_completion_markdown_output": str(hardware_completion_markdown_output),
            "completion_audit_path": str(completion_audit_path),
            "completion_audit_output": str(completion_audit_output),
        },
        "thresholds": {
            "min_accepted_views": min_accepted_views,
            "min_phase_views": min_phase_views,
        },
        "probe": probe,
        "validation": validation,
        "final_report_checks": final_report_checks,
        "missing_paths": [str(path) for path in missing],
        "next_commands": next_commands,
        "notes": [
            "status is non-invasive: it does not open the camera or read frames",
            "accepted=true requires real, non-dry-run passive capture plus ready passive/phase comparison outputs and saved final validation evidence",
        ],
    }


def missing_hardware_paths(
    probe_report_path: Path,
    capture_dir: Path,
    capture_audit_path: Path,
    calibration_dir: Path,
    comparison_dir: Path,
    phase_dir: Path,
    phase_comparison_dir: Path,
    validation_output: Path,
    evidence_output: Path,
) -> list[Path]:
    required = [
        probe_report_path,
        capture_dir / "manifest.json",
        capture_dir / "session.json",
        capture_audit_path,
        calibration_dir / "calibration.json",
        calibration_dir / "manifest.json",
        calibration_dir / "summary.md",
        comparison_dir / "result.json",
        comparison_dir / "manifest.json",
        comparison_dir / "review.html",
        comparison_dir / "prediction.json",
        comparison_dir / "artifacts" / "ranking.csv",
        comparison_dir / "artifacts" / "ranking.svg",
        phase_dir / "capture_manifest.json",
        phase_dir / "session.json",
        phase_comparison_dir / "result.json",
        phase_comparison_dir / "manifest.json",
        phase_comparison_dir / "review.html",
        phase_comparison_dir / "prediction.json",
        phase_comparison_dir / "artifacts" / "ranking.csv",
        phase_comparison_dir / "artifacts" / "ranking.svg",
        validation_output,
        validation_output.with_suffix(".md"),
        evidence_output,
    ]
    return [path for path in required if not path.exists()]


def missing_final_report_paths(validation_output: Path, evidence_output: Path) -> list[Path]:
    return [path for path in [validation_output, validation_output.with_suffix(".md"), evidence_output] if not path.exists()]


def validate_final_report_artifacts(
    validation_output: Path,
    evidence_output: Path,
    expected_validation: dict[str, Any],
    status_output: Path | None = None,
) -> list[dict[str, Any]]:
    validation_markdown_output = validation_output.with_suffix(".md")
    saved_validation = read_json(validation_output)
    saved_validation_markdown = read_text(validation_markdown_output)
    saved_evidence_markdown = read_text(evidence_output)
    saved_status = read_json(status_output) if status_output is not None else {}
    expected_validation_markdown = hardware_validation_markdown(expected_validation)
    expected_evidence_markdown = hardware_evidence_markdown(expected_validation, validation_path=validation_output)
    expected_status_bound_evidence_markdown = hardware_evidence_markdown(
        expected_validation,
        validation_path=validation_output,
        status_result=saved_status,
        status_path=status_output,
    )
    saved_status_matches_current_validation = saved_status.get("validation") == expected_validation
    evidence_matches_current_artifacts = saved_evidence_markdown == expected_evidence_markdown or (
        saved_status.get("accepted") is True
        and saved_status_matches_current_validation
        and saved_evidence_markdown == expected_status_bound_evidence_markdown
    )
    return [
        check("final validation json exists", validation_output.exists(), str(validation_output)),
        check("final validation markdown exists", validation_markdown_output.exists(), str(validation_markdown_output)),
        check("final evidence markdown exists", evidence_output.exists(), str(evidence_output)),
        check("final validation json is accepted", saved_validation.get("accepted") is True, saved_validation.get("accepted")),
        check("final validation json has no issues", saved_validation.get("issue_count") == 0, saved_validation.get("issue_count")),
        check("final validation json matches current artifacts", saved_validation == expected_validation, validation_output_compare_evidence(saved_validation, expected_validation)),
        check("final validation markdown matches current artifacts", saved_validation_markdown == expected_validation_markdown, str(validation_markdown_output)),
        check(
            "final evidence markdown matches current artifacts",
            evidence_matches_current_artifacts,
            final_evidence_compare_evidence(evidence_output, status_output, saved_status, saved_status_matches_current_validation),
        ),
    ]


def final_evidence_compare_evidence(
    evidence_output: Path,
    status_output: Path | None,
    saved_status: dict[str, Any],
    status_validation_matches_current: bool,
) -> dict[str, Any]:
    return {
        "evidence": str(evidence_output),
        "status": str(status_output) if status_output is not None else None,
        "status_accepted": saved_status.get("accepted"),
        "status_validation_matches_current": status_validation_matches_current,
    }


def validation_output_compare_evidence(saved_validation: dict[str, Any], expected_validation: dict[str, Any]) -> dict[str, Any]:
    return {
        "saved_status": saved_validation.get("status"),
        "expected_status": expected_validation.get("status"),
        "saved_accepted": saved_validation.get("accepted"),
        "expected_accepted": expected_validation.get("accepted"),
        "saved_issue_count": saved_validation.get("issue_count"),
        "expected_issue_count": expected_validation.get("issue_count"),
    }


def hardware_next_commands(
    probe_report_path: Path,
    capture_dir: Path,
    capture_audit_path: Path,
    calibration_dir: Path,
    comparison_dir: Path,
    phase_dir: Path,
    phase_comparison_dir: Path,
    validation_output: Path,
    evidence_output: Path,
    status_output: Path,
    status_markdown_output: Path,
    hardware_audit_output: Path,
    hardware_audit_markdown_output: Path,
    hardware_completion_output: Path,
    hardware_completion_markdown_output: Path,
    completion_audit_path: Path,
    completion_audit_output: Path,
    min_accepted_views: int,
    min_phase_views: int,
) -> list[str]:
    commands = []
    commands.append(f"uv run camera-calib-lab hardware probe --output {probe_report_path}")
    commands.extend(
        [
            "uv run camera-calib-lab target generate --target checkerboard.board --output runs/targets/hardware_checkerboard.png --square-px 90 --margin-px 60",
            f"uv run camera-calib-lab capture passive-gui --config configs/default_checkerboard_capture.yaml --output {capture_dir} --views 12 --device 0",
            f"uv run camera-calib-lab capture audit --session {capture_dir} --output {capture_audit_path}",
            f"uv run camera-calib-lab calibrate run --session {capture_dir} --method checkerboard.mono.opencv --output {calibration_dir}",
            f"uv run camera-calib-lab compare mono --session {capture_dir} --output {comparison_dir}",
            f"uv run camera-calib-lab capture phase-gui --config configs/default_phase_capture.yaml --output {phase_dir} --views 3 --device 0",
            f"uv run camera-calib-lab compare mono --session {phase_dir} --methods phase.mono.reprojection.strict,phase.mono.reprojection.relaxed --output {phase_comparison_dir}",
            f"uv run camera-calib-lab hardware finalize --probe-report {probe_report_path} --capture {capture_dir} --capture-audit {capture_audit_path} --calibration {calibration_dir} --comparison {comparison_dir} --phase {phase_dir} --phase-comparison {phase_comparison_dir} --validation-output {validation_output} --evidence-output {evidence_output} --status-output {status_output} --status-markdown-output {status_markdown_output} --hardware-audit-output {hardware_audit_output} --hardware-audit-markdown-output {hardware_audit_markdown_output} --hardware-completion-output {hardware_completion_output} --hardware-completion-markdown-output {hardware_completion_markdown_output} --completion-audit {completion_audit_path} --completion-audit-output {completion_audit_output} --min-accepted-views {min_accepted_views} --min-phase-views {min_phase_views}",
            hardware_audit_command(
                status_output=status_output,
                evidence_output=evidence_output,
                hardware_audit_output=hardware_audit_output,
                hardware_audit_markdown_output=hardware_audit_markdown_output,
                completion_audit_path=completion_audit_path,
                completion_audit_output=completion_audit_output,
            ),
            hardware_complete_command(
                status_output=status_output,
                evidence_output=evidence_output,
                hardware_audit_output=hardware_audit_output,
                hardware_audit_markdown_output=hardware_audit_markdown_output,
                completion_audit_path=completion_audit_output,
                hardware_completion_output=hardware_completion_output,
                hardware_completion_markdown_output=hardware_completion_markdown_output,
            ),
        ]
    )
    return commands


def hardware_audit_command(
    status_output: Path,
    evidence_output: Path,
    hardware_audit_output: Path,
    hardware_audit_markdown_output: Path,
    completion_audit_path: Path,
    completion_audit_output: Path,
) -> str:
    return (
        f"uv run camera-calib-lab hardware audit --status {status_output} --evidence {evidence_output} "
        f"--output {hardware_audit_output} --markdown-output {hardware_audit_markdown_output} "
        f"--completion-audit {completion_audit_path} --completion-audit-output {completion_audit_output}"
    )


def hardware_complete_command(
    status_output: Path,
    evidence_output: Path,
    hardware_audit_output: Path,
    hardware_audit_markdown_output: Path,
    completion_audit_path: Path,
    hardware_completion_output: Path,
    hardware_completion_markdown_output: Path,
) -> str:
    return (
        f"uv run camera-calib-lab hardware complete --status {status_output} --evidence {evidence_output} "
        f"--hardware-audit {hardware_audit_output} --hardware-audit-markdown {hardware_audit_markdown_output} "
        f"--completion-audit {completion_audit_path} --output {hardware_completion_output} "
        f"--markdown-output {hardware_completion_markdown_output}"
    )


def hardware_status_markdown(report: dict[str, Any]) -> str:
    probe = report.get("probe", {}) if isinstance(report.get("probe", {}), dict) else {}
    validation = report.get("validation", {}) if isinstance(report.get("validation", {}), dict) else {}
    final_report_checks = report.get("final_report_checks", [])
    inputs = report.get("inputs", {}) if isinstance(report.get("inputs", {}), dict) else {}
    thresholds = report.get("thresholds", {}) if isinstance(report.get("thresholds", {}), dict) else {}
    lines = [
        "# Hardware Validation Status",
        "",
        f"- status: {report.get('status', 'unknown')}",
        f"- accepted: {str(report.get('accepted', False)).lower()}",
        f"- probe_status: {probe.get('status', 'unknown')}",
        f"- validation_status: {validation.get('status', 'unknown')}",
        f"- min_accepted_views: {thresholds.get('min_accepted_views', 'unknown')}",
        f"- min_phase_views: {thresholds.get('min_phase_views', 'unknown')}",
        "",
        "## Inputs",
        "",
    ]
    if inputs:
        lines.extend(f"- {key}: `{value}`" for key, value in inputs.items())
    else:
        lines.append("- none")
    lines.extend([
        "",
        "## Missing Paths",
        "",
    ])
    missing_paths = report.get("missing_paths", [])
    if missing_paths:
        lines.extend(f"- `{path}`" for path in missing_paths)
    else:
        lines.append("- none")
    lines.extend(["", "## Probe Failed Checks", ""])
    lines.extend(checks_markdown(probe.get("checks", [])))
    lines.extend(["", "## Validation Failed Checks", ""])
    lines.extend(checks_markdown(validation.get("checks", [])))
    lines.extend(["", "## Final Report Failed Checks", ""])
    lines.extend(checks_markdown(final_report_checks))
    lines.extend(["", "## Final Report Check Evidence", ""])
    lines.extend(check_evidence_markdown(final_report_checks))
    lines.extend(["", "## Next Commands", ""])
    next_commands = report.get("next_commands", [])
    if next_commands:
        lines.append("```bash")
        lines.extend(str(command) for command in next_commands)
        lines.append("```")
    else:
        lines.append("- none")
    lines.append("")
    return "\n".join(lines)


def hardware_validation_markdown(result: dict[str, Any]) -> str:
    lines = [
        "# Hardware Validation Result",
        "",
        f"- status: {result.get('status', 'unknown')}",
        f"- accepted: {str(result.get('accepted', False)).lower()}",
        f"- issue_count: {result.get('issue_count', 'unknown')}",
        "",
        "## Inputs",
        "",
    ]
    for key in [
        "probe_report_path",
        "capture_dir",
        "capture_audit_path",
        "calibration_dir",
        "comparison_dir",
        "phase_dir",
        "phase_comparison_dir",
    ]:
        value = result.get(key)
        if value:
            lines.append(f"- {key}: `{value}`")
    lines.extend(["", "## Failed Checks", ""])
    lines.extend(checks_markdown(result.get("checks", [])))
    lines.extend(["", "## Check Evidence", ""])
    lines.extend(check_evidence_markdown(result.get("checks", [])))
    lines.append("")
    return "\n".join(lines)


def hardware_evidence_markdown(
    result: dict[str, Any],
    validation_path: Path | None = None,
    status_result: dict[str, Any] | None = None,
    status_path: Path | None = None,
) -> str:
    accepted = result.get("accepted") is True
    status_accepted = None if status_result is None else status_result.get("accepted") is True
    audit_accepted = accepted and status_accepted is True
    lines = [
        "# Hardware Validation Evidence",
        "",
        f"- status: {result.get('status', 'unknown')}",
        f"- accepted: {str(accepted).lower()}",
        f"- issue_count: {result.get('issue_count', 'unknown')}",
    ]
    if validation_path is not None:
        lines.append(f"- validation: `{validation_path}`")
    if status_path is not None:
        lines.append(f"- final_status: `{status_path}`")
    if status_accepted is not None:
        lines.append(f"- final_status_accepted: {str(status_accepted).lower()}")
    lines.extend(["", "## Completion Audit Update", ""])
    if audit_accepted:
        lines.append(
            "- Hardware validation and final status are accepted; the completion audit can cite this status-bound evidence for the real USB-camera gate."
        )
    elif accepted and status_accepted is None:
        lines.append("- Hardware validation is accepted, but final status is not bound; run `hardware finalize`, `hardware audit`, and `hardware complete` before marking the real USB-camera gate complete.")
    elif accepted and status_accepted is False:
        lines.append("- Hardware validation is accepted, but final status is not accepted; do not mark the real USB-camera gate complete.")
    else:
        lines.append("- Hardware validation is not accepted; do not mark the real USB-camera gate complete.")
    lines.extend(["", "## Completion Audit Snippet", ""])
    if audit_accepted:
        lines.extend(
            [
                "| Requirement | Evidence | Status |",
                "|---|---|---|",
                "| Real USB camera method comparisons | `hardware finalize` accepted the saved real passive/phase artifacts, validation JSON/Markdown, status-bound evidence Markdown, and final status reports; this evidence is ready for `hardware audit`, and final completion still requires `hardware complete` to accept the completion bundle | Audit Ready |",
            ]
        )
    else:
        lines.extend(
            [
                "| Requirement | Evidence | Status |",
                "|---|---|---|",
                "| Real USB camera method comparisons | Hardware validation is not completion-audit ready; keep the completion audit row incomplete until `hardware finalize`, `hardware audit`, and `hardware complete` return success with status-bound evidence | Incomplete |",
            ]
        )
    lines.extend(["", "## Inputs", ""])
    input_keys = [
        "probe_report_path",
        "capture_dir",
        "capture_audit_path",
        "calibration_dir",
        "comparison_dir",
        "phase_dir",
        "phase_comparison_dir",
    ]
    input_lines = [f"- {key}: `{result[key]}`" for key in input_keys if result.get(key)]
    lines.extend(input_lines or ["- none"])
    lines.extend(["", "## Failed Checks", ""])
    lines.extend(checks_markdown(result.get("checks", [])))
    lines.extend(["", "## Accepted Check Evidence", ""])
    lines.extend(accepted_check_evidence_markdown(result.get("checks", [])))
    lines.append("")
    return "\n".join(lines)


def validate_completion_audit_evidence(status_path: Path, evidence_path: Path) -> dict[str, Any]:
    status = read_json(status_path)
    evidence = read_text(evidence_path)
    final_checks = status.get("final_report_checks", []) if isinstance(status.get("final_report_checks", []), list) else []
    final_checks_accepted = bool(final_checks) and all(isinstance(item, dict) and item.get("accepted") is True for item in final_checks)
    checks = [
        check("hardware status exists", status_path.exists(), str(status_path)),
        check("hardware evidence exists", evidence_path.exists(), str(evidence_path)),
        check("hardware status is accepted", status.get("accepted") is True, status.get("accepted")),
        check("hardware status final checks are accepted", final_checks_accepted, len(final_checks)),
        check("hardware evidence is status-bound", "final_status_accepted: true" in evidence, str(evidence_path)),
        check("hardware evidence has audit-ready snippet", "| Audit Ready |" in evidence, str(evidence_path)),
    ]
    accepted = all(item["accepted"] for item in checks)
    return {
        "schema_version": 1,
        "accepted": accepted,
        "status": "ready" if accepted else "partial",
        "status_path": str(status_path),
        "evidence_path": str(evidence_path),
        "checks": checks,
        "issue_count": sum(1 for item in checks if not item["accepted"]),
    }


def validate_hardware_completion_bundle(
    status_path: Path = Path("runs/experiments/hardware_status.json"),
    evidence_path: Path = Path("runs/experiments/hardware_evidence.md"),
    hardware_audit_path: Path = Path("runs/experiments/hardware_completion_audit.json"),
    hardware_audit_markdown_path: Path = Path("runs/experiments/hardware_completion_audit.md"),
    completion_audit_path: Path = Path("docs/completion_audit_20260611.md"),
) -> dict[str, Any]:
    status_bound_gate = validate_completion_audit_evidence(status_path, evidence_path)
    audit = read_json(hardware_audit_path)
    audit_markdown = read_text(hardware_audit_markdown_path)
    expected_audit_markdown = completion_audit_markdown(audit)
    completion_audit = read_text(completion_audit_path)
    audit_checks = audit.get("checks", []) if isinstance(audit.get("checks", []), list) else []
    real_usb_rows = [
        line
        for line in completion_audit.splitlines()
        if line.startswith(REAL_USB_COMPLETION_ROW_PREFIX)
    ]
    checks = [
        check(
            "status-bound evidence gate is accepted",
            status_bound_gate.get("accepted") is True,
            {
                "status": str(status_path),
                "evidence": str(evidence_path),
                "issue_count": status_bound_gate.get("issue_count"),
            },
        ),
        check("hardware completion audit json exists", hardware_audit_path.exists(), str(hardware_audit_path)),
        check("hardware completion audit markdown exists", hardware_audit_markdown_path.exists(), str(hardware_audit_markdown_path)),
        check("hardware completion audit json is accepted", audit.get("accepted") is True, audit.get("accepted")),
        check("hardware completion audit json has no issues", audit.get("issue_count") == 0, audit.get("issue_count")),
        check("hardware completion audit status path matches", audit.get("status_path") == str(status_path), audit.get("status_path")),
        check("hardware completion audit evidence path matches", audit.get("evidence_path") == str(evidence_path), audit.get("evidence_path")),
        check("hardware completion audit updated completion audit", audit.get("completion_audit_updated") is True, audit.get("completion_audit_updated")),
        check("hardware completion audit output matches checked completion audit", audit.get("completion_audit_output") == str(completion_audit_path), audit.get("completion_audit_output")),
        check(
            "hardware completion audit recorded update check",
            passed_check_exists(audit_checks, "completion audit updated"),
            check_names(audit_checks),
        ),
        check(
            "hardware completion audit recorded output write check",
            passed_check_exists(audit_checks, "completion audit output written"),
            check_names(audit_checks),
        ),
        check("hardware completion audit markdown is accepted", "- accepted: true" in audit_markdown, str(hardware_audit_markdown_path)),
        check("hardware completion audit markdown matches json", audit_markdown == expected_audit_markdown, str(hardware_audit_markdown_path)),
        check("completion audit document exists", completion_audit_path.exists(), str(completion_audit_path)),
        check(
            "completion audit has one real USB row",
            len(real_usb_rows) == 1,
            {"row_count": len(real_usb_rows), "completion_audit": str(completion_audit_path)},
        ),
        check(
            "completion audit marks real USB row audit-ready",
            len(real_usb_rows) == 1 and "| Audit Ready |" in real_usb_rows[0],
            real_usb_rows[0] if real_usb_rows else "",
        ),
        check(
            "completion audit does not pre-mark real USB row achieved",
            len(real_usb_rows) == 1 and "| Achieved |" not in real_usb_rows[0],
            real_usb_rows[0] if real_usb_rows else "",
        ),
        check("completion audit cites current status path", f"`{status_path}`" in completion_audit, str(status_path)),
        check("completion audit cites current evidence path", f"`{evidence_path}`" in completion_audit, str(evidence_path)),
        check(
            "completion audit decision allows goal completion",
            "The active rebuild goal can be marked complete" in completion_audit,
            str(completion_audit_path),
        ),
        check("completion audit decision requires hardware complete", "`hardware complete`" in completion_audit, str(completion_audit_path)),
    ]
    accepted = all(item["accepted"] for item in checks)
    return {
        "schema_version": 1,
        "accepted": accepted,
        "status": "ready" if accepted else "partial",
        "status_path": str(status_path),
        "evidence_path": str(evidence_path),
        "hardware_audit_path": str(hardware_audit_path),
        "hardware_audit_markdown_path": str(hardware_audit_markdown_path),
        "completion_audit_path": str(completion_audit_path),
        "status_bound_gate": status_bound_gate,
        "checks": checks,
        "issue_count": sum(1 for item in checks if not item["accepted"]),
    }


def passed_check_exists(checks: list[Any], name: str) -> bool:
    return any(isinstance(item, dict) and item.get("name") == name and item.get("accepted") is True for item in checks)


def check_names(checks: list[Any]) -> list[str]:
    return [str(item.get("name", "")) for item in checks if isinstance(item, dict)]


def hardware_completion_bundle_markdown(result: dict[str, Any]) -> str:
    lines = [
        "# Hardware Completion Bundle",
        "",
        f"- status: {result.get('status', 'unknown')}",
        f"- accepted: {str(result.get('accepted', False)).lower()}",
        f"- issue_count: {result.get('issue_count', 'unknown')}",
        f"- status_path: `{result.get('status_path', '')}`",
        f"- evidence_path: `{result.get('evidence_path', '')}`",
        f"- hardware_audit_path: `{result.get('hardware_audit_path', '')}`",
        f"- hardware_audit_markdown_path: `{result.get('hardware_audit_markdown_path', '')}`",
        f"- completion_audit_path: `{result.get('completion_audit_path', '')}`",
        f"- completion_bundle_output: `{result.get('completion_bundle_output', '')}`",
        f"- completion_bundle_markdown_output: `{result.get('completion_bundle_markdown_output', '')}`",
        "",
        "## Final Completion Evidence",
        "",
    ]
    if result.get("accepted") is True:
        lines.append(
            "- This accepted bundle is the final hardware gate evidence required after `hardware finalize` and `hardware audit`; it proves the saved status, evidence, hardware-audit, audit-ready completion audit, and bundle outputs agree."
        )
    else:
        lines.append(
            "- This bundle is not accepted and cannot be used as final hardware completion evidence."
        )
    lines.extend([
        "",
        "## Failed Checks",
        "",
    ])
    lines.extend(checks_markdown(result.get("checks", [])))
    lines.extend(["", "## Check Evidence", ""])
    lines.extend(check_evidence_markdown(result.get("checks", [])))
    lines.extend(["", "## Status-Bound Evidence Gate", ""])
    status_bound_gate = result.get("status_bound_gate", {}) if isinstance(result.get("status_bound_gate", {}), dict) else {}
    lines.extend(check_evidence_markdown(status_bound_gate.get("checks", [])))
    lines.append("")
    return "\n".join(lines)


def completion_audit_markdown(result: dict[str, Any]) -> str:
    lines = [
        "# Hardware Completion Audit Gate",
        "",
        f"- status: {result.get('status', 'unknown')}",
        f"- accepted: {str(result.get('accepted', False)).lower()}",
        f"- issue_count: {result.get('issue_count', 'unknown')}",
        f"- status_path: `{result.get('status_path', '')}`",
        f"- evidence_path: `{result.get('evidence_path', '')}`",
        f"- completion_audit_path: `{result.get('completion_audit_path', '')}`",
        f"- completion_audit_output: `{result.get('completion_audit_output', '')}`",
        f"- completion_audit_updated: {str(result.get('completion_audit_updated', False)).lower()}",
    ]
    if result.get("completion_audit_error"):
        lines.append(f"- completion_audit_error: `{result.get('completion_audit_error')}`")
    lines.extend([
        "",
        "## Failed Checks",
        "",
    ])
    lines.extend(checks_markdown(result.get("checks", [])))
    lines.extend(["", "## Check Evidence", ""])
    lines.extend(check_evidence_markdown(result.get("checks", [])))
    lines.append("")
    return "\n".join(lines)


def completion_audit_update_result(
    audit_result: dict[str, Any],
    completion_audit_path: Path,
    completion_audit_output: Path,
) -> tuple[dict[str, Any], str | None]:
    result = {**audit_result, "checks": list(audit_result.get("checks", []))}
    result["completion_audit_path"] = str(completion_audit_path)
    if result.get("accepted") is not True:
        result["completion_audit_error"] = "hardware audit must be accepted before updating completion audit"
        return result, None
    try:
        source = completion_audit_path.read_text(encoding="utf-8")
        updated_audit = update_completion_audit_markdown(source, result)
    except (OSError, ValueError) as exc:
        result["accepted"] = False
        result["status"] = "partial"
        result["completion_audit_error"] = str(exc)
        result["checks"].append(
            check(
                "completion audit updated",
                False,
                {"completion_audit": str(completion_audit_path), "error": str(exc)},
            )
        )
        result["issue_count"] = sum(1 for item in result["checks"] if not item["accepted"])
        return result, None
    result["checks"].append(
        check(
            "completion audit updated",
            True,
            {"completion_audit": str(completion_audit_path), "output": str(completion_audit_output)},
        )
    )
    result["completion_audit_output"] = str(completion_audit_output)
    result["completion_audit_updated"] = True
    result["issue_count"] = sum(1 for item in result["checks"] if not item["accepted"])
    return result, updated_audit


def update_completion_audit_markdown(source_markdown: str, audit_result: dict[str, Any]) -> str:
    if audit_result.get("accepted") is not True:
        raise ValueError("completion audit update requires accepted hardware audit evidence")
    status_path = str(audit_result.get("status_path", ""))
    evidence_path = str(audit_result.get("evidence_path", ""))
    lines = source_markdown.splitlines()
    row_indexes = [index for index, line in enumerate(lines) if line.startswith(REAL_USB_COMPLETION_ROW_PREFIX)]
    if len(row_indexes) != 1:
        raise ValueError("completion audit must contain exactly one real USB-camera requirement row")
    lines[row_indexes[0]] = (
        f"{REAL_USB_COMPLETION_ROW_PREFIX} `hardware audit` accepted status-bound final hardware evidence; "
        f"`hardware complete` must still accept the final bundle; see `{status_path}`, `{evidence_path}`, "
        "`hardware_completion_audit.md`, `hardware_completion_bundle.md`, and `hardware_status.md` for full pass/fail evidence | Audit Ready |"
    )
    updated = "\n".join(lines).rstrip() + "\n"
    updated = updated.replace(
        "The remaining blockers for calling the rebuild complete are:\n\n"
        "1. The method-comparison protocol requires local real-data comparisons before migration completion. Current tests cover synthetic, dry-run local capture paths, and injectable OpenCV app loops, but not real USB camera datasets.",
        "The remaining blocker for calling the rebuild complete is:\n\n"
        "1. The final hardware completion bundle must be accepted by `hardware complete`.",
    )
    updated = replace_completion_decision(updated, audit_result)
    return updated


def replace_completion_decision(source_markdown: str, audit_result: dict[str, Any]) -> str:
    heading = "## Completion Decision"
    if heading not in source_markdown:
        return source_markdown.rstrip() + "\n\n" + completion_decision_markdown(audit_result)
    before, _heading, _after = source_markdown.partition(heading)
    return before.rstrip() + "\n\n" + completion_decision_markdown(audit_result)


def completion_decision_markdown(audit_result: dict[str, Any]) -> str:
    return (
        "## Completion Decision\n\n"
        "The active rebuild goal can be marked complete after `hardware complete` accepts this generated audit evidence as part of the final bundle.\n\n"
        "Required final hardware gates:\n\n"
        "- `hardware audit` accepted the status-bound final hardware evidence.\n"
        "- `hardware complete` must accept the final hardware completion bundle.\n"
        f"- status: `{audit_result.get('status_path', '')}`\n"
        f"- evidence: `{audit_result.get('evidence_path', '')}`\n"
    )


def checks_markdown(checks: Any) -> list[str]:
    if not isinstance(checks, list) or not checks:
        return ["- none"]
    failed = [item for item in checks if isinstance(item, dict) and not item.get("accepted")]
    if not failed:
        return ["- none"]
    lines = []
    for item in failed:
        evidence = json.dumps(item.get("evidence"), sort_keys=True)
        lines.append(f"- {item.get('name', 'unknown check')}: `{evidence}`")
    return lines


def check_evidence_markdown(checks: Any) -> list[str]:
    if not isinstance(checks, list) or not checks:
        return ["- none"]
    lines = []
    for item in checks:
        if not isinstance(item, dict):
            continue
        status = "pass" if item.get("accepted") else "fail"
        evidence = json.dumps(item.get("evidence"), sort_keys=True)
        lines.append(f"- {status} - {item.get('name', 'unknown check')}: `{evidence}`")
    return lines or ["- none"]


def accepted_check_evidence_markdown(checks: Any) -> list[str]:
    if not isinstance(checks, list) or not checks:
        return ["- none"]
    lines = []
    for item in checks:
        if not isinstance(item, dict) or not item.get("accepted"):
            continue
        evidence = json.dumps(item.get("evidence"), sort_keys=True)
        lines.append(f"- {item.get('name', 'unknown check')}: `{evidence}`")
    return lines or ["- none"]


def validate_capture_dir(capture_dir: Path, min_accepted_views: int) -> list[dict[str, Any]]:
    manifest_path = capture_dir / "manifest.json"
    session_path = capture_dir / "session.json"
    manifest = read_json(manifest_path)
    session = read_json(session_path)
    frame_count = int(manifest.get("frame_count", len(session.get("frames", [])) or 0))
    return [
        check("capture manifest exists", manifest_path.exists(), str(manifest_path)),
        check("capture session exists", session_path.exists(), str(session_path)),
        check("capture status is ready", manifest.get("status") == "ready", manifest.get("status")),
        check("capture is not dry-run", manifest.get("dry_run") is False, manifest.get("dry_run")),
        check("capture source is real", session.get("source") == "real", session.get("source")),
        check("capture has enough views", frame_count >= min_accepted_views, frame_count),
    ]


def validate_probe_report(probe_report_path: Path) -> list[dict[str, Any]]:
    report = read_json(probe_report_path)
    display = report.get("display", {}) if isinstance(report.get("display", {}), dict) else {}
    video_devices = report.get("video_devices", []) if isinstance(report.get("video_devices", []), list) else []
    return [
        check("probe report exists", probe_report_path.exists(), str(probe_report_path)),
        check("probe status is ready", report.get("status") == "ready", report.get("status")),
        check("probe accepted hardware environment", report.get("accepted") is True, report.get("accepted")),
        check("probe recorded video devices", bool(video_devices), video_devices),
        check("probe recorded display environment", bool(display.get("DISPLAY") or display.get("WAYLAND_DISPLAY")), display),
    ]


def validate_calibration_dir(calibration_dir: Path, expected_session: Path | None = None) -> list[dict[str, Any]]:
    manifest_path = calibration_dir / "manifest.json"
    calibration_path = calibration_dir / "calibration.json"
    summary_path = calibration_dir / "summary.md"
    manifest = read_json(manifest_path)
    calibration = read_json(calibration_path)
    metrics = calibration.get("metrics", {}) if isinstance(calibration.get("metrics", {}), dict) else {}
    checks = [
        check("calibration manifest exists", manifest_path.exists(), str(manifest_path)),
        check("calibration result exists", calibration_path.exists(), str(calibration_path)),
        check("calibration status is ready", calibration.get("status") == "ready", calibration.get("status")),
        check("validation_rms_px is recorded", metrics.get("validation_rms_px") is not None, metrics.get("validation_rms_px")),
        check("calibration summary exists", summary_path.exists(), str(summary_path)),
    ]
    if expected_session is not None:
        checks.append(
            check(
                "calibration session matches capture",
                path_matches(manifest.get("session"), expected_session),
                manifest.get("session"),
            )
        )
    return checks


def validate_comparison_dir(
    comparison_dir: Path,
    expected_session: Path | None = None,
    required_methods: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    result_path = comparison_dir / "result.json"
    manifest_path = comparison_dir / "manifest.json"
    result = read_json(result_path)
    manifest = read_json(manifest_path)
    dataset = result.get("dataset", {}) if isinstance(result.get("dataset", {}), dict) else {}
    methods = set(result.get("methods", [])) if isinstance(result.get("methods", []), list) else set()
    ranked_methods = {
        str(row.get("method"))
        for row in result.get("rankings", [])
        if isinstance(row, dict) and row.get("method") is not None
    }
    checks = [
        check("comparison result exists", result_path.exists(), str(result_path)),
        check("comparison manifest exists", manifest_path.exists(), str(manifest_path)),
        check("comparison status is ready", result.get("status") == "ready", result.get("status")),
        check("comparison has rankings", bool(result.get("rankings")), len(result.get("rankings", []))),
        check("comparison is session-backed", "session" in dataset, dataset.get("session")),
        check("comparison review exists", (comparison_dir / "review.html").exists(), str(comparison_dir / "review.html")),
        check("comparison prediction exists", (comparison_dir / "prediction.json").exists(), str(comparison_dir / "prediction.json")),
        check("comparison ranking csv exists", (comparison_dir / "artifacts" / "ranking.csv").exists(), str(comparison_dir / "artifacts" / "ranking.csv")),
        check("comparison ranking svg exists", (comparison_dir / "artifacts" / "ranking.svg").exists(), str(comparison_dir / "artifacts" / "ranking.svg")),
    ]
    if expected_session is not None:
        checks.append(
            check(
                "comparison session matches capture",
                path_matches(dataset.get("session"), expected_session),
                dataset.get("session"),
            )
        )
    for method_id in required_methods:
        checks.extend(
            [
                check(f"comparison includes method {method_id}", method_id in methods, sorted(methods)),
                check(f"comparison ranks method {method_id}", method_id in ranked_methods, sorted(ranked_methods)),
            ]
        )
    return checks


def validate_capture_audit(
    audit_path: Path,
    min_accepted_views: int,
    expected_session_id: str | None = None,
) -> list[dict[str, Any]]:
    audit = read_json(audit_path)
    checks = [
        check("capture audit exists", audit_path.exists(), str(audit_path)),
        check("capture audit status is ready", audit.get("status") == "ready", audit.get("status")),
        check("capture audit has no missing frames", audit.get("missing_frame_count") == 0, audit.get("missing_frame_count")),
        check("capture audit has no unreadable frames", audit.get("unreadable_frame_count") == 0, audit.get("unreadable_frame_count")),
        check("capture audit has enough frame sets", int(audit.get("frame_set_count", 0) or 0) >= min_accepted_views, audit.get("frame_set_count")),
    ]
    if expected_session_id is not None:
        checks.append(
            check(
                "capture audit session matches capture",
                audit.get("session_id") == expected_session_id,
                audit.get("session_id"),
            )
        )
    return checks


def validate_phase_dir(phase_dir: Path, min_phase_views: int) -> list[dict[str, Any]]:
    capture_manifest_path = phase_dir / "capture_manifest.json"
    session_path = phase_dir / "session.json"
    capture_manifest = read_json(capture_manifest_path)
    session = read_json(session_path)
    expected_phase_frames = int(capture_manifest.get("phase_frame_count", 0) or 0)
    frames = session.get("frames", []) if isinstance(session.get("frames", []), list) else []
    full_sequences = [
        frame
        for frame in frames
        if frame.get("frame_role") == "phase_sequence" and len(frame.get("frame_paths", [])) > 1
    ]
    complete_sequences = [
        frame
        for frame in full_sequences
        if expected_phase_frames <= 0 or len(frame.get("frame_paths", [])) == expected_phase_frames
    ]
    return [
        check("phase capture manifest exists", capture_manifest_path.exists(), str(capture_manifest_path)),
        check("phase session exists", session_path.exists(), str(session_path)),
        check("phase capture status is ready", capture_manifest.get("status") == "ready", capture_manifest.get("status")),
        check("phase source is real", session.get("source") == "real", session.get("source")),
        check("phase capture root matches session", path_matches(capture_manifest.get("session_root"), phase_dir), capture_manifest.get("session_root")),
        check("phase capture records enough views", int(capture_manifest.get("frame_set_count", 0) or 0) >= min_phase_views, capture_manifest.get("frame_set_count")),
        check("phase session has sequence frames", bool(full_sequences), len(full_sequences)),
        check("phase session has enough sequence views", len(full_sequences) >= min_phase_views, len(full_sequences)),
        check(
            "phase sequences have complete frame count",
            bool(full_sequences) and len(complete_sequences) == len(full_sequences),
            {"complete": len(complete_sequences), "sequences": len(full_sequences), "expected_phase_frames": expected_phase_frames},
        ),
    ]


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return payload


def read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def check(name: str, accepted: bool, evidence: Any) -> dict[str, Any]:
    return {"name": name, "accepted": bool(accepted), "evidence": evidence}


def prefixed_checks(prefix: str, checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**item, "name": f"{prefix}{item['name']}"} for item in checks]


def capture_session_id(capture_dir: Path) -> str | None:
    session = read_json(capture_dir / "session.json")
    session_id = session.get("session_id")
    return str(session_id) if session_id is not None else None


def path_matches(actual: Any, expected: Path) -> bool:
    if actual is None:
        return False
    actual_path = Path(str(actual))
    if str(actual_path) == str(expected):
        return True
    return actual_path.resolve() == expected.resolve()
