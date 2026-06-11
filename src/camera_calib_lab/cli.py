from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from camera_calib_lab.app.passive_capture_app import PassiveCaptureApp
from camera_calib_lab.app.phase_capture_app import PhaseCaptureApp
from camera_calib_lab.app.review_app import review_app_manifest
from camera_calib_lab.capture.audit import audit_capture_session
from camera_calib_lab.experiments.runner import run_experiment_config
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.io.session_io import read_capture_session
from camera_calib_lab.pipelines.calibration_pipeline import run_calibration_session
from camera_calib_lab.pipelines.capture_pipeline import capture_request_parts_from_config, run_passive_capture_from_config
from camera_calib_lab.pipelines.comparison_pipeline import requested_method_ids, run_comparison_config, run_mono_session_comparison
from camera_calib_lab.pipelines.detection_pipeline import run_detection_on_session
from camera_calib_lab.pipelines.hardware_pipeline import (
    render_hardware_evidence,
    run_hardware_audit,
    run_hardware_complete,
    run_hardware_finalize,
    run_hardware_probe,
    run_hardware_status,
    run_hardware_validate,
)
from camera_calib_lab.pipelines.package_pipeline import export_package_from_run, verify_package_dir
from camera_calib_lab.pipelines.simulation_pipeline import (
    run_session_prediction,
    run_simulation_experiment,
    run_simulation_session,
)
from camera_calib_lab.pipelines.target_pipeline import generate_target_artifact, inspect_target
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry
from camera_calib_lab.registries.targets import target_registry
from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.registries.solvers import solver_registry
from camera_calib_lab.registries.metrics import metric_registry
from camera_calib_lab.registries.simulators import simulator_registry


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.handler(args))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CameraCalibLab calibration and experiment CLI.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    plugins = subparsers.add_parser("plugins", help="Inspect built-in plugin registries.")
    plugin_subparsers = plugins.add_subparsers(dest="plugin_command", required=True)
    list_plugins = plugin_subparsers.add_parser("list", help="List registered built-in plugins.")
    list_plugins.set_defaults(handler=plugins_list)

    target = subparsers.add_parser("target", help="Generate and inspect calibration targets.")
    target_subparsers = target.add_subparsers(dest="target_command", required=True)
    generate_target = target_subparsers.add_parser("generate", help="Generate a target image.")
    generate_target.add_argument("--target", default="charuco.board")
    generate_target.add_argument("--output", required=True)
    generate_target.add_argument("--width", type=int, default=1600)
    generate_target.add_argument("--height", type=int, default=1100)
    generate_target.add_argument("--margin-px", type=int, default=40)
    generate_target.add_argument("--square-px", type=int, default=80)
    generate_target.add_argument("--spacing-px", type=int, default=72)
    generate_target.add_argument("--screen-ppi", type=float, default=0.0)
    generate_target.set_defaults(handler=target_generate)
    inspect_target = target_subparsers.add_parser("inspect", help="Inspect a registered target or generated target artifact.")
    inspect_target.add_argument("--target", default="")
    inspect_target.add_argument("--path", default="")
    inspect_target.set_defaults(handler=target_inspect)

    capture = subparsers.add_parser("capture", help="Capture local calibration sessions.")
    capture_subparsers = capture.add_subparsers(dest="capture_command", required=True)
    passive_capture = capture_subparsers.add_parser("passive", help="Capture a passive mono calibration session.")
    passive_capture.add_argument("--config", required=True)
    passive_capture.add_argument("--output", default="")
    passive_capture.add_argument("--views", type=int, default=0)
    passive_capture.add_argument("--device", default="")
    passive_capture.add_argument("--dry-run", action="store_true")
    passive_capture.set_defaults(handler=capture_passive)
    passive_capture_gui = capture_subparsers.add_parser("passive-gui", help="Run the local OpenCV passive capture UI.")
    passive_capture_gui.add_argument("--config", required=True)
    passive_capture_gui.add_argument("--output", default="")
    passive_capture_gui.add_argument("--views", type=int, default=0)
    passive_capture_gui.add_argument("--device", default="")
    passive_capture_gui.add_argument("--dry-run", action="store_true")
    passive_capture_gui.set_defaults(handler=capture_passive_gui)
    phase_capture_gui = capture_subparsers.add_parser("phase-gui", help="Run the local phase display/capture UI.")
    phase_capture_gui.add_argument("--config", required=True)
    phase_capture_gui.add_argument("--output", default="")
    phase_capture_gui.add_argument("--views", type=int, default=0)
    phase_capture_gui.add_argument("--device", default="")
    phase_capture_gui.add_argument("--assets-only", action="store_true")
    phase_capture_gui.set_defaults(handler=capture_phase_gui)
    audit_capture = capture_subparsers.add_parser("audit", help="Audit a captured session folder.")
    audit_capture.add_argument("--session", required=True)
    audit_capture.add_argument("--output", default="")
    audit_capture.set_defaults(handler=capture_audit)
    detect_capture = capture_subparsers.add_parser("detect", help="Run the configured detector on a captured session.")
    detect_capture.add_argument("--session", required=True)
    detect_capture.add_argument("--detector", default="")
    detect_capture.add_argument("--output", default="")
    detect_capture.set_defaults(handler=capture_detect)

    detect = subparsers.add_parser("detect", help="Run detector plugins on captured sessions.")
    detect_subparsers = detect.add_subparsers(dest="detect_command", required=True)
    run_detection = detect_subparsers.add_parser("run", help="Run a detector or method detector on a captured session.")
    run_detection.add_argument("--session", required=True)
    run_detection.add_argument("--detector", default="")
    run_detection.add_argument("--method", default="")
    run_detection.add_argument("--output", default="")
    run_detection.set_defaults(handler=detect_run)

    calibrate = subparsers.add_parser("calibrate", help="Run calibration from a captured session.")
    calibrate_subparsers = calibrate.add_subparsers(dest="calibrate_command", required=True)
    run_calibration = calibrate_subparsers.add_parser("run", help="Detect and solve a captured session with a method.")
    run_calibration.add_argument("--session", required=True)
    run_calibration.add_argument("--method", default="")
    run_calibration.add_argument("--output", default="")
    run_calibration.set_defaults(handler=calibrate_run)

    compare = subparsers.add_parser("compare", help="Run method-comparison experiments.")
    compare_subparsers = compare.add_subparsers(dest="compare_command", required=True)
    compare_mono = compare_subparsers.add_parser("mono", help="Run a mono method comparison config.")
    compare_mono.add_argument("--config", default="")
    compare_mono.add_argument("--session", default="")
    compare_mono.add_argument("--methods", default="")
    compare_mono.add_argument("--output", default="")
    compare_mono.set_defaults(handler=compare_mono_run)
    compare_stereo = compare_subparsers.add_parser("stereo", help="Run a stereo method comparison config.")
    compare_stereo.add_argument("--config", required=True)
    compare_stereo.add_argument("--output", default="")
    compare_stereo.set_defaults(handler=compare_stereo_run)

    simulate = subparsers.add_parser("simulate", help="Generate synthetic simulation artifacts.")
    simulate_subparsers = simulate.add_subparsers(dest="simulate_command", required=True)
    simulate_session = simulate_subparsers.add_parser("session", help="Generate a synthetic observation session.")
    simulate_session.add_argument("--config", required=True)
    simulate_session.add_argument("--output", required=True)
    simulate_session.set_defaults(handler=simulate_session_run)
    simulate_phase_pattern = simulate_subparsers.add_parser("phase-pattern", help="Run a phase pattern simulation experiment.")
    simulate_phase_pattern.add_argument("--config", required=True)
    simulate_phase_pattern.add_argument("--output", required=True)
    simulate_phase_pattern.set_defaults(handler=simulate_phase_pattern_run)
    simulate_pose_coverage = simulate_subparsers.add_parser("pose-coverage", help="Run a pose coverage simulation experiment.")
    simulate_pose_coverage.add_argument("--config", required=True)
    simulate_pose_coverage.add_argument("--output", required=True)
    simulate_pose_coverage.set_defaults(handler=simulate_pose_coverage_run)
    simulate_predict = simulate_subparsers.add_parser("predict", help="Predict readiness from a saved capture session.")
    simulate_predict.add_argument("--session", required=True)
    simulate_predict.add_argument("--output", required=True)
    simulate_predict.set_defaults(handler=simulate_predict_run)

    inspect = subparsers.add_parser("inspect", help="Inspect local artifacts and review UI entry points.")
    inspect_subparsers = inspect.add_subparsers(dest="inspect_command", required=True)
    inspect_review = inspect_subparsers.add_parser("review", help="Print the static review UI manifest for an artifact.")
    inspect_review.add_argument("--artifact", default="")
    inspect_review.add_argument("--repo-root", default=".")
    inspect_review.add_argument("--host", default="127.0.0.1")
    inspect_review.add_argument("--port", type=int, default=4173)
    inspect_review.set_defaults(handler=inspect_review_run)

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

    experiment = subparsers.add_parser("experiment", help="Run config-driven experiments.")
    experiment_subparsers = experiment.add_subparsers(dest="experiment_command", required=True)
    run_experiment = experiment_subparsers.add_parser("run", help="Run an experiment definition.")
    run_experiment.add_argument("--config", required=True)
    run_experiment.add_argument("--output", default="")
    run_experiment.set_defaults(handler=experiment_run)

    package = subparsers.add_parser("package", help="Export and verify runtime calibration packages.")
    package_subparsers = package.add_subparsers(dest="package_command", required=True)
    export_package = package_subparsers.add_parser("export", help="Export a runtime package from an experiment run.")
    export_package.add_argument("--run", required=True)
    export_package.add_argument("--output", required=True)
    export_package.set_defaults(handler=package_export)
    verify_package = package_subparsers.add_parser("verify", help="Verify a runtime package directory.")
    verify_package.add_argument("--package-dir", required=True)
    verify_package.add_argument("--output", default="")
    verify_package.set_defaults(handler=package_verify)

    return parser


def plugins_list(_args: argparse.Namespace) -> int:
    load_builtin_plugins()
    payload = {
        "targets": target_registry.ids(),
        "detectors": detector_registry.ids(),
        "solvers": solver_registry.ids(),
        "methods": method_registry.ids(),
        "metrics": metric_registry.ids(),
        "simulators": simulator_registry.ids(),
    }
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def target_generate(args: argparse.Namespace) -> int:
    metadata = generate_target_artifact(
        target_id=str(args.target),
        output_path=Path(args.output),
        width=int(args.width),
        height=int(args.height),
        margin_px=int(args.margin_px),
        square_px=int(args.square_px),
        spacing_px=int(args.spacing_px),
        screen_ppi=float(args.screen_ppi),
    )
    print(json.dumps(metadata, indent=2, sort_keys=True))
    return 0


def target_inspect(args: argparse.Namespace) -> int:
    payload = inspect_target(
        target_id=str(args.target or ""),
        artifact_path=Path(args.path) if args.path else None,
    )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def experiment_run(args: argparse.Namespace) -> int:
    output = Path(args.output) if args.output else None
    result = run_experiment_config(Path(args.config), output)
    print(json.dumps(result.to_json_dict(), indent=2, sort_keys=True))
    return 0 if str(result.status) in {"ready", "partial"} else 1


def simulate_session_run(args: argparse.Namespace) -> int:
    manifest = run_simulation_session(Path(args.config), Path(args.output))
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") == "ready" else 1


def simulate_phase_pattern_run(args: argparse.Namespace) -> int:
    result = run_simulation_experiment(Path(args.config), Path(args.output), expected_experiment_id="phase_pattern_sweep")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("status") in {"ready", "partial"} else 1


def simulate_pose_coverage_run(args: argparse.Namespace) -> int:
    result = run_simulation_experiment(Path(args.config), Path(args.output), expected_experiment_id="pose_coverage_sweep")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("status") in {"ready", "partial"} else 1


def simulate_predict_run(args: argparse.Namespace) -> int:
    manifest = run_session_prediction(Path(args.session), Path(args.output))
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") == "ready" else 1


def inspect_review_run(args: argparse.Namespace) -> int:
    artifact_path = Path(args.artifact) if args.artifact else None
    manifest = review_app_manifest(
        Path(args.repo_root),
        artifact_path=artifact_path,
        host=str(args.host),
        port=int(args.port),
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") in {"ready", "partial"} else 1


def capture_passive(args: argparse.Namespace) -> int:
    manifest = run_passive_capture_from_config(
        config_path=Path(args.config),
        output_path=Path(args.output) if args.output else None,
        view_count=int(args.views),
        device=args.device,
        dry_run=bool(args.dry_run),
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") == "ready" else 1


def capture_passive_gui(args: argparse.Namespace) -> int:
    parts = capture_request_parts_from_config(
        config_path=Path(args.config),
        output_path=Path(args.output) if args.output else None,
        view_count=int(args.views),
        device=args.device,
    )
    manifest = PassiveCaptureApp(
        request=parts.passive_request(dry_run=bool(args.dry_run)),
        detector_id=str(parts.capture_config.get("detector", "")),
    ).run()
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") == "ready" else 1


def capture_phase_gui(args: argparse.Namespace) -> int:
    parts = capture_request_parts_from_config(
        config_path=Path(args.config),
        output_path=Path(args.output) if args.output else None,
        view_count=int(args.views),
        device=args.device,
    )
    if parts.target.target_type != "phase_screen":
        raise ValueError(f"phase-gui requires a phase target, got {parts.target.target_type}")
    app = PhaseCaptureApp(
        target=parts.target.default_spec(),
        output_dir=parts.output,
        image_size=(parts.camera.width_px, parts.camera.height_px),
        screen_ppi=float(parts.capture_config.get("screen_ppi", 0.0)),
        camera=None if args.assets_only else parts.camera,
        device=parts.device,
        view_count=parts.view_count,
    )
    manifest = app.run()
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") == "ready" else 1


def capture_audit(args: argparse.Namespace) -> int:
    session = read_capture_session(Path(args.session))
    result = audit_capture_session(session)
    if args.output:
        write_json(Path(args.output), result)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("status") == "ready" else 1


def capture_detect(args: argparse.Namespace) -> int:
    payload = run_detection_on_session(
        session_path=Path(args.session),
        output_path=Path(args.output) if args.output else None,
        detector_id=str(args.detector or ""),
        method_id="",
    )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload["status"] in {"ready", "partial"} else 1


def detect_run(args: argparse.Namespace) -> int:
    payload = run_detection_on_session(
        session_path=Path(args.session),
        output_path=Path(args.output) if args.output else None,
        detector_id=str(args.detector or ""),
        method_id=str(args.method or ""),
    )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload["status"] in {"ready", "partial"} else 1


def calibrate_run(args: argparse.Namespace) -> int:
    manifest = run_calibration_session(
        session_path=Path(args.session),
        output_dir=Path(args.output) if args.output else None,
        method_id=str(args.method or ""),
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if str(manifest.get("status")) in {"ready", "partial"} else 1


def compare_mono_run(args: argparse.Namespace) -> int:
    if args.session:
        result = run_mono_session_comparison(
            session_path=Path(args.session),
            output_dir=Path(args.output) if args.output else None,
            method_ids=requested_method_ids(str(args.methods or "")),
        )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if str(result.get("status")) in {"ready", "partial"} else 1
    return compare_run(args, expected_topology="mono")


def compare_stereo_run(args: argparse.Namespace) -> int:
    return compare_run(args, expected_topology="stereo")


def compare_run(args: argparse.Namespace, expected_topology: str) -> int:
    if not args.config:
        raise ValueError(f"compare {expected_topology} requires --config")
    result = run_comparison_config(Path(args.config), Path(args.output) if args.output else None, expected_topology)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if str(result.get("status")) in {"ready", "partial"} else 1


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


def package_export(args: argparse.Namespace) -> int:
    package = export_package_from_run(Path(args.run), Path(args.output))
    print(json.dumps(package, indent=2, sort_keys=True))
    return 0 if str(package.get("status")) == "ready" else 1


def package_verify(args: argparse.Namespace) -> int:
    output = Path(args.output) if args.output else None
    result = verify_package_dir(Path(args.package_dir), output)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("accepted") else 1
