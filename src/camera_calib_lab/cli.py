from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from camera_calib_lab.commands.calibrate import configure_calibrate
from camera_calib_lab.commands.capture import configure_capture
from camera_calib_lab.commands.compare import configure_compare
from camera_calib_lab.commands.detect import configure_detect
from camera_calib_lab.commands.experiment import configure_experiment
from camera_calib_lab.commands.inspect import configure_inspect
from camera_calib_lab.commands.package import configure_package
from camera_calib_lab.commands.plugins import configure_plugins
from camera_calib_lab.commands.simulate import configure_simulate
from camera_calib_lab.commands.target import configure_target
from camera_calib_lab.pipelines.hardware_pipeline import (
    render_hardware_evidence,
    run_hardware_audit,
    run_hardware_complete,
    run_hardware_finalize,
    run_hardware_probe,
    run_hardware_status,
    run_hardware_validate,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.handler(args))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CameraCalibLab calibration and experiment CLI.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    configure_plugins(subparsers)
    configure_target(subparsers)
    configure_capture(subparsers)
    configure_detect(subparsers)
    configure_calibrate(subparsers)
    configure_compare(subparsers)
    configure_simulate(subparsers)

    configure_inspect(subparsers)

    hardware = subparsers.add_parser("hardware", help="Validate real hardware calibration artifacts.")
    hardware_subparsers = hardware.add_subparsers(dest="hardware_command", required=True)
    hardware_probe = hardware_subparsers.add_parser(
        "probe",
        help="Check non-invasive hardware readiness.",
        description="Check video device nodes and display environment without opening cameras or reading frames.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    hardware_probe.add_argument("--output", default="", help="Optional hardware probe JSON output path.")
    hardware_probe.set_defaults(handler=hardware_probe_run)
    hardware_status = hardware_subparsers.add_parser(
        "status",
        help="Report hardware validation status and next commands.",
        description=(
            "Inspect saved real-hardware artifact paths without opening cameras, then print missing inputs "
            "and the exact hardware finalize, audit, and complete commands for the final evidence chain."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    hardware_status.add_argument("--probe-report", default="runs/experiments/hardware_probe.json", help="Saved non-invasive hardware probe JSON.")
    hardware_status.add_argument("--capture", default="captures/local/hardware_checkerboard_mono", help="Passive real-camera capture session directory.")
    hardware_status.add_argument("--capture-audit", default="runs/experiments/hardware_checkerboard_mono_audit.json", help="Capture audit JSON for the passive session.")
    hardware_status.add_argument("--calibration", default="runs/calibrations/hardware_checkerboard_mono", help="Calibration output directory for the passive session.")
    hardware_status.add_argument("--comparison", default="runs/experiments/hardware_mono_method_compare", help="Passive mono method-comparison output directory.")
    hardware_status.add_argument("--phase", default="captures/local/hardware_phase_session", help="Phase display/camera capture session directory.")
    hardware_status.add_argument("--phase-comparison", default="runs/experiments/hardware_phase_gate_compare", help="Strict/relaxed phase method-comparison output directory.")
    hardware_status.add_argument("--validation-output", default="runs/experiments/hardware_validation.json", help="Final hardware validation JSON expected from hardware finalize.")
    hardware_status.add_argument("--evidence-output", default="runs/experiments/hardware_evidence.md", help="Status-bound hardware evidence Markdown expected from hardware finalize.")
    hardware_status.add_argument("--hardware-audit-output", default="runs/experiments/hardware_completion_audit.json", help="Hardware completion-audit JSON output path used by hardware audit.")
    hardware_status.add_argument("--hardware-audit-markdown-output", default="runs/experiments/hardware_completion_audit.md", help="Hardware completion-audit Markdown output path used by hardware audit.")
    hardware_status.add_argument("--hardware-completion-output", default="runs/experiments/hardware_completion_bundle.json", help="Final hardware completion bundle JSON output path used by hardware complete.")
    hardware_status.add_argument("--hardware-completion-markdown-output", default="runs/experiments/hardware_completion_bundle.md", help="Final hardware completion bundle Markdown output path used by hardware complete.")
    hardware_status.add_argument("--completion-audit", default="docs/completion_audit_20260611.md", help="Completion audit Markdown to update to Audit Ready.")
    hardware_status.add_argument("--completion-audit-output", default="docs/completion_audit_20260611.md", help="Where hardware audit writes the Audit Ready completion audit.")
    hardware_status.add_argument("--min-accepted-views", type=int, default=10, help="Minimum accepted passive capture views required by final validation.")
    hardware_status.add_argument("--min-phase-views", type=int, default=3, help="Minimum complete phase sequence views required by final validation.")
    hardware_status.add_argument("--output", default="", help="Optional hardware status JSON output path.")
    hardware_status.add_argument("--markdown-output", default="", help="Optional hardware status Markdown output path.")
    hardware_status.set_defaults(handler=hardware_status_run)
    hardware_validate = hardware_subparsers.add_parser(
        "validate",
        help="Validate saved real-camera protocol outputs.",
        description=(
            "Validate saved passive and phase real-hardware artifacts for the final gate. "
            "Dry-run, synthetic, stale, or session-mismatched artifacts are rejected."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    hardware_validate.add_argument("--probe-report", default="", help="Optional saved non-invasive hardware probe JSON.")
    hardware_validate.add_argument("--capture", required=True, help="Passive real-camera capture session directory.")
    hardware_validate.add_argument("--capture-audit", default="", help="Capture audit JSON for the passive session.")
    hardware_validate.add_argument("--calibration", default="", help="Calibration output directory for the passive session.")
    hardware_validate.add_argument("--comparison", default="", help="Passive mono method-comparison output directory.")
    hardware_validate.add_argument("--phase", default="", help="Phase display/camera capture session directory.")
    hardware_validate.add_argument("--phase-comparison", default="", help="Strict/relaxed phase method-comparison output directory.")
    hardware_validate.add_argument("--min-accepted-views", type=int, default=10, help="Minimum accepted passive capture views required.")
    hardware_validate.add_argument("--min-phase-views", type=int, default=3, help="Minimum complete phase sequence views required.")
    hardware_validate.add_argument("--output", default="", help="Optional hardware validation JSON output path.")
    hardware_validate.add_argument("--markdown-output", default="", help="Optional hardware validation Markdown output path.")
    hardware_validate.set_defaults(handler=hardware_validate_run)
    hardware_evidence = hardware_subparsers.add_parser(
        "evidence",
        help="Summarize saved hardware validation evidence.",
        description=(
            "Render hardware validation JSON as Markdown evidence. "
            "Pass --status to bind the evidence to an accepted final status before the Audit Ready gate."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    hardware_evidence.add_argument("--validation", required=True, help="Hardware validation JSON produced by hardware validate or hardware finalize.")
    hardware_evidence.add_argument("--status", default="", help="Optional final hardware status JSON used to make evidence status-bound.")
    hardware_evidence.add_argument("--output", default="", help="Optional hardware evidence Markdown output path.")
    hardware_evidence.set_defaults(handler=hardware_evidence_run)
    hardware_finalize = hardware_subparsers.add_parser(
        "finalize",
        help="Write and verify final hardware validation evidence.",
        description=(
            "Validate saved real passive/phase artifacts, write final validation/status/evidence files, "
            "update the completion audit to Audit Ready through hardware audit, and prepare paths for hardware complete."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    hardware_finalize.add_argument("--probe-report", default="runs/experiments/hardware_probe.json", help="Saved non-invasive hardware probe JSON.")
    hardware_finalize.add_argument("--capture", default="captures/local/hardware_checkerboard_mono", help="Passive real-camera capture session directory.")
    hardware_finalize.add_argument("--capture-audit", default="runs/experiments/hardware_checkerboard_mono_audit.json", help="Capture audit JSON for the passive session.")
    hardware_finalize.add_argument("--calibration", default="runs/calibrations/hardware_checkerboard_mono", help="Calibration output directory for the passive session.")
    hardware_finalize.add_argument("--comparison", default="runs/experiments/hardware_mono_method_compare", help="Passive mono method-comparison output directory.")
    hardware_finalize.add_argument("--phase", default="captures/local/hardware_phase_session", help="Phase display/camera capture session directory.")
    hardware_finalize.add_argument("--phase-comparison", default="runs/experiments/hardware_phase_gate_compare", help="Strict/relaxed phase method-comparison output directory.")
    hardware_finalize.add_argument("--validation-output", default="runs/experiments/hardware_validation.json", help="Final hardware validation JSON output path.")
    hardware_finalize.add_argument("--evidence-output", default="runs/experiments/hardware_evidence.md", help="Final status-bound hardware evidence Markdown output path.")
    hardware_finalize.add_argument("--status-output", default="runs/experiments/hardware_status.json", help="Final hardware status JSON output path.")
    hardware_finalize.add_argument("--status-markdown-output", default="runs/experiments/hardware_status.md", help="Final hardware status Markdown output path.")
    hardware_finalize.add_argument("--hardware-audit-output", default="runs/experiments/hardware_completion_audit.json", help="Hardware completion-audit JSON output path.")
    hardware_finalize.add_argument("--hardware-audit-markdown-output", default="runs/experiments/hardware_completion_audit.md", help="Hardware completion-audit Markdown output path.")
    hardware_finalize.add_argument("--hardware-completion-output", default="runs/experiments/hardware_completion_bundle.json", help="Final hardware completion bundle JSON output path for hardware complete.")
    hardware_finalize.add_argument("--hardware-completion-markdown-output", default="runs/experiments/hardware_completion_bundle.md", help="Final hardware completion bundle Markdown output path for hardware complete.")
    hardware_finalize.add_argument("--completion-audit", default="docs/completion_audit_20260611.md", help="Completion audit Markdown to update to Audit Ready.")
    hardware_finalize.add_argument("--completion-audit-output", default="docs/completion_audit_20260611.md", help="Where hardware audit writes the Audit Ready completion audit.")
    hardware_finalize.add_argument("--min-accepted-views", type=int, default=10, help="Minimum accepted passive capture views required by final validation.")
    hardware_finalize.add_argument("--min-phase-views", type=int, default=3, help="Minimum complete phase sequence views required by final validation.")
    hardware_finalize.set_defaults(handler=hardware_finalize_run)
    hardware_audit = hardware_subparsers.add_parser(
        "audit",
        help="Check whether final hardware evidence can update the completion audit.",
        description="Verify saved final hardware status/evidence and, when requested, update the completion audit to Audit Ready.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    hardware_audit.add_argument("--status", default="runs/experiments/hardware_status.json", help="Final hardware status JSON written by hardware finalize.")
    hardware_audit.add_argument("--evidence", default="runs/experiments/hardware_evidence.md", help="Status-bound hardware evidence Markdown.")
    hardware_audit.add_argument("--output", default="", help="Optional hardware completion-audit JSON output path.")
    hardware_audit.add_argument("--markdown-output", default="", help="Optional hardware completion-audit Markdown output path.")
    hardware_audit.add_argument("--completion-audit", default="", help="Completion audit Markdown to update after the Audit Ready gate passes.")
    hardware_audit.add_argument("--completion-audit-output", default="", help="Where to write the updated completion audit; defaults to the input path when omitted.")
    hardware_audit.set_defaults(handler=hardware_audit_run)
    hardware_complete = hardware_subparsers.add_parser(
        "complete",
        help="Verify the artifact-only final hardware completion bundle.",
        description=(
            "Verify the artifact-only final hardware completion bundle from saved status/evidence, "
            "hardware-audit JSON/Markdown, and the audit-ready completion audit, "
            "then write and read back the final hardware completion bundle JSON/Markdown. "
            "This command does not reopen cameras or regenerate captures."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    hardware_complete.add_argument("--status", default="runs/experiments/hardware_status.json", help="Final hardware status JSON accepted by hardware finalize.")
    hardware_complete.add_argument("--evidence", default="runs/experiments/hardware_evidence.md", help="Status-bound hardware evidence Markdown accepted by hardware audit.")
    hardware_complete.add_argument("--hardware-audit", default="runs/experiments/hardware_completion_audit.json", help="Accepted hardware completion-audit JSON.")
    hardware_complete.add_argument("--hardware-audit-markdown", default="runs/experiments/hardware_completion_audit.md", help="Markdown rendering that must match the hardware completion-audit JSON.")
    hardware_complete.add_argument("--completion-audit", default="docs/completion_audit_20260611.md", help="Audit-ready completion audit Markdown updated by hardware audit.")
    hardware_complete.add_argument("--output", default="", help="Final hardware completion bundle JSON output path.")
    hardware_complete.add_argument("--markdown-output", default="", help="Final hardware completion bundle Markdown output path.")
    hardware_complete.set_defaults(handler=hardware_complete_run)

    configure_experiment(subparsers)
    configure_package(subparsers)

    return parser


def hardware_validate_run(args: argparse.Namespace) -> int:
    result = run_hardware_validate(
        probe_report_path=Path(args.probe_report) if args.probe_report else None,
        capture_dir=Path(args.capture),
        capture_audit_path=Path(args.capture_audit) if args.capture_audit else None,
        calibration_dir=Path(args.calibration) if args.calibration else None,
        comparison_dir=Path(args.comparison) if args.comparison else None,
        phase_dir=Path(args.phase) if args.phase else None,
        phase_comparison_dir=Path(args.phase_comparison) if args.phase_comparison else None,
        min_accepted_views=int(args.min_accepted_views),
        min_phase_views=int(args.min_phase_views),
        output_path=Path(args.output) if args.output else None,
        markdown_output_path=Path(args.markdown_output) if args.markdown_output else None,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["accepted"] else 1


def hardware_probe_run(args: argparse.Namespace) -> int:
    result = run_hardware_probe(Path(args.output) if args.output else None)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["accepted"] else 1


def hardware_status_run(args: argparse.Namespace) -> int:
    result = run_hardware_status(
        probe_report_path=Path(args.probe_report),
        capture_dir=Path(args.capture),
        capture_audit_path=Path(args.capture_audit),
        calibration_dir=Path(args.calibration),
        comparison_dir=Path(args.comparison),
        phase_dir=Path(args.phase),
        phase_comparison_dir=Path(args.phase_comparison),
        validation_output=Path(args.validation_output),
        evidence_output=Path(args.evidence_output),
        hardware_audit_output=Path(args.hardware_audit_output),
        hardware_audit_markdown_output=Path(args.hardware_audit_markdown_output),
        hardware_completion_output=Path(args.hardware_completion_output),
        hardware_completion_markdown_output=Path(args.hardware_completion_markdown_output),
        completion_audit_path=Path(args.completion_audit),
        completion_audit_output=Path(args.completion_audit_output),
        min_accepted_views=int(args.min_accepted_views),
        min_phase_views=int(args.min_phase_views),
        output_path=Path(args.output) if args.output else None,
        markdown_output_path=Path(args.markdown_output) if args.markdown_output else None,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["accepted"] else 1


def hardware_evidence_run(args: argparse.Namespace) -> int:
    result = render_hardware_evidence(
        validation_path=Path(args.validation),
        status_path=Path(args.status) if args.status else None,
        output_path=Path(args.output) if args.output else None,
    )
    print(result.markdown)
    return 0 if result.accepted else 1


def hardware_finalize_run(args: argparse.Namespace) -> int:
    result = run_hardware_finalize(
        probe_report_path=Path(args.probe_report),
        capture_dir=Path(args.capture),
        capture_audit_path=Path(args.capture_audit),
        calibration_dir=Path(args.calibration),
        comparison_dir=Path(args.comparison),
        phase_dir=Path(args.phase),
        phase_comparison_dir=Path(args.phase_comparison),
        validation_output=Path(args.validation_output),
        evidence_output=Path(args.evidence_output),
        status_output=Path(args.status_output),
        status_markdown_output=Path(args.status_markdown_output),
        audit_output=Path(args.hardware_audit_output),
        audit_markdown_output=Path(args.hardware_audit_markdown_output),
        hardware_completion_output=Path(args.hardware_completion_output),
        hardware_completion_markdown_output=Path(args.hardware_completion_markdown_output),
        completion_audit_path=Path(args.completion_audit),
        completion_audit_output=Path(args.completion_audit_output),
        min_accepted_views=int(args.min_accepted_views),
        min_phase_views=int(args.min_phase_views),
    )
    print(json.dumps(result.status_result, indent=2, sort_keys=True))
    return 0 if result.audit_result["accepted"] else 1


def hardware_audit_run(args: argparse.Namespace) -> int:
    result = run_hardware_audit(
        status_path=Path(args.status),
        evidence_path=Path(args.evidence),
        output_path=Path(args.output) if args.output else None,
        markdown_output_path=Path(args.markdown_output) if args.markdown_output else None,
        completion_audit_path=Path(args.completion_audit) if args.completion_audit else None,
        completion_audit_output=Path(args.completion_audit_output) if args.completion_audit_output else None,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["accepted"] else 1


def hardware_complete_run(args: argparse.Namespace) -> int:
    result = run_hardware_complete(
        status_path=Path(args.status),
        evidence_path=Path(args.evidence),
        hardware_audit_path=Path(args.hardware_audit),
        hardware_audit_markdown_path=Path(args.hardware_audit_markdown),
        completion_audit_path=Path(args.completion_audit),
        output_path=Path(args.output) if args.output else None,
        markdown_output_path=Path(args.markdown_output) if args.markdown_output else None,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["accepted"] else 1
