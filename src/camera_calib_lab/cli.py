from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Sequence

from camera_calib_lab.app.passive_capture_app import PassiveCaptureApp
from camera_calib_lab.app.phase_capture_app import PhaseCaptureApp
from camera_calib_lab.app.review_app import review_app_manifest
from camera_calib_lab.capture.audit import audit_capture_session
from camera_calib_lab.capture.passive_session import PassiveCaptureRequest, run_passive_capture
from camera_calib_lab.contracts.camera import CameraSpec
from camera_calib_lab.contracts.experiment import ExperimentResult
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.diagnostics.hardware_validation import (
    completion_audit_markdown,
    completion_audit_update_result,
    hardware_completion_bundle_markdown,
    hardware_evidence_markdown,
    hardware_status_markdown,
    hardware_status_report,
    hardware_validation_markdown,
    probe_hardware_environment,
    validate_completion_audit_evidence,
    validate_hardware_completion_bundle,
    validate_hardware_artifacts,
)
from camera_calib_lab.experiments.report import experiment_summary_markdown
from camera_calib_lab.experiments.runner import (
    rank_method_rows,
    result_with_artifacts,
    run_experiment_config,
    write_experiment_report_artifacts,
    write_prediction_report,
)
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.io.session_io import read_capture_session
from camera_calib_lab.pipelines.simulation_pipeline import (
    run_session_prediction,
    run_simulation_experiment,
    run_simulation_session,
)
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry
from camera_calib_lab.registries.targets import target_registry
from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.registries.solvers import solver_registry
from camera_calib_lab.registries.metrics import metric_registry
from camera_calib_lab.registries.simulators import simulator_registry
from camera_calib_lab.packaging.export import export_runtime_package
from camera_calib_lab.packaging.verify import verify_runtime_package
from camera_calib_lab.targets.checkerboard import write_checkerboard_image
from camera_calib_lab.targets.charuco import write_charuco_board_image
from camera_calib_lab.targets.circle_grid import write_circle_grid_image
from camera_calib_lab.targets.phase.assets import write_phase_assets
from camera_calib_lab.io.yaml_io import read_yaml, write_yaml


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
    load_builtin_plugins()
    target = target_registry.get(args.target)
    spec = target.default_spec()
    target_spec = TargetSpec(
        target_id=spec.target_id,
        target_type=spec.target_type,
        parameters=spec.parameters,
        physical_units=spec.physical_units,
    )
    if spec.target_type == "charuco":
        metadata = write_charuco_board_image(
            target_spec,
            Path(args.output),
            image_size=(int(args.width), int(args.height)),
            margin_px=int(args.margin_px),
        )
    elif spec.target_type == "checkerboard":
        metadata = write_checkerboard_image(
            target_spec,
            Path(args.output),
            square_px=int(args.square_px),
            margin_px=int(args.margin_px),
        )
    elif spec.target_type == "circle_grid":
        metadata = write_circle_grid_image(
            target_spec,
            Path(args.output),
            spacing_px=int(args.spacing_px),
            margin_px=int(args.margin_px),
        )
    elif spec.target_type == "phase_screen":
        metadata = write_phase_assets(
            target_spec,
            Path(args.output),
            image_size=(int(args.width), int(args.height)),
            screen_ppi=float(args.screen_ppi),
        )
    else:
        raise ValueError(
            "target generate currently supports charuco.board, checkerboard.board, circle_grid.board, and phase.screen"
        )
    print(json.dumps(metadata, indent=2, sort_keys=True))
    return 0


def target_inspect(args: argparse.Namespace) -> int:
    if not args.target and not args.path:
        raise ValueError("target inspect requires --target, --path, or both")
    load_builtin_plugins()
    payload: dict[str, Any] = {"status": "ready"}
    if args.target:
        target = target_registry.get(args.target)
        payload["registered_target"] = {
            "id": target.id,
            "name": target.name,
            "target_type": target.target_type,
            "default_spec": target.default_spec().to_json_dict(),
        }
    if args.path:
        payload["artifact"] = inspect_target_artifact(Path(args.path))
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def inspect_target_artifact(path: Path) -> dict[str, Any]:
    metadata_path = target_metadata_path(path)
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{metadata_path} must contain a JSON object")
    target = payload.get("target", {})
    return {
        "path": str(path),
        "metadata_path": str(metadata_path),
        "kind": "phase_assets" if path.is_dir() else "target_image",
        "status": str(payload.get("status", "ready")),
        "target_id": target.get("target_id") if isinstance(target, dict) else None,
        "target_type": target.get("target_type") if isinstance(target, dict) else None,
        "image_size_px": payload.get("image_size_px"),
        "frame_count": len(payload.get("frames", [])) if isinstance(payload.get("frames", []), list) else 0,
        "metadata": payload,
    }


def target_metadata_path(path: Path) -> Path:
    if path.is_dir():
        candidate = path / "manifest.json"
    elif path.suffix == ".json":
        candidate = path
    else:
        candidate = path.with_suffix(path.suffix + ".json")
    if not candidate.exists():
        raise FileNotFoundError(f"target metadata not found: {candidate}")
    return candidate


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
    load_builtin_plugins()
    target, camera, output, view_count, device, _capture_config = capture_request_parts(args)
    manifest = run_passive_capture(
        PassiveCaptureRequest(
            session_root=output,
            target=target.default_spec(),
            camera=camera,
            view_count=view_count,
            device=device,
            dry_run=bool(args.dry_run),
        )
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") == "ready" else 1


def capture_passive_gui(args: argparse.Namespace) -> int:
    load_builtin_plugins()
    target, camera, output, view_count, device, capture_config = capture_request_parts(args)
    request = PassiveCaptureRequest(
        session_root=output,
        target=target.default_spec(),
        camera=camera,
        view_count=view_count,
        device=device,
        dry_run=bool(args.dry_run),
    )
    manifest = PassiveCaptureApp(
        request=request,
        detector_id=str(capture_config.get("detector", "")),
    ).run()
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") == "ready" else 1


def capture_phase_gui(args: argparse.Namespace) -> int:
    load_builtin_plugins()
    target, camera, output, view_count, device, capture_config = capture_request_parts(args)
    if target.target_type != "phase_screen":
        raise ValueError(f"phase-gui requires a phase target, got {target.target_type}")
    app = PhaseCaptureApp(
        target=target.default_spec(),
        output_dir=output,
        image_size=(camera.width_px, camera.height_px),
        screen_ppi=float(capture_config.get("screen_ppi", 0.0)),
        camera=None if args.assets_only else camera,
        device=device,
        view_count=view_count,
    )
    manifest = app.run()
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") == "ready" else 1


def capture_request_parts(args: argparse.Namespace) -> tuple[Any, CameraSpec, Path, int, str | int, dict[str, Any]]:
    raw_config = read_yaml(Path(args.config))
    capture_config = raw_config.get("capture", {})
    outputs = raw_config.get("outputs", {})
    if not isinstance(capture_config, dict) or not isinstance(outputs, dict):
        raise ValueError("capture config must contain mapping keys: capture and outputs")
    target_id = str(capture_config.get("target", "checkerboard.board"))
    target = target_registry.get(target_id)
    camera_config = capture_config.get("camera", {})
    if not isinstance(camera_config, dict):
        raise ValueError("capture.camera must be a mapping")
    width = int(camera_config.get("width_px", 1280))
    height = int(camera_config.get("height_px", 720))
    camera = CameraSpec(
        camera_id=str(camera_config.get("camera_id", "cam1")),
        width_px=width,
        height_px=height,
        fps=float(camera_config.get("fps", 30.0)),
    )
    output = Path(args.output) if args.output else Path(str(outputs.get("root", "captures/local/passive_session")))
    view_count = int(args.views or capture_config.get("view_count", 1))
    device = args.device if args.device else camera_config.get("device", 0)
    return target, camera, output, view_count, device, capture_config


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


def run_detection_on_session(
    session_path: Path,
    output_path: Path | None,
    detector_id: str = "",
    method_id: str = "",
) -> dict[str, Any]:
    load_builtin_plugins()
    session = read_capture_session(session_path)
    resolved_method_id = method_id
    if method_id:
        method = method_registry.get(method_id)
        if method.topology != session.topology:
            raise ValueError(f"{method_id} requires {method.topology} observations, but session is {session.topology}")
        if method.target_id != session.target.target_id:
            raise ValueError(f"{method_id} expects target {method.target_id}, but session uses {session.target.target_id}")
        if detector_id and detector_id != method.detector_id:
            raise ValueError(f"{method_id} uses detector {method.detector_id}, not {detector_id}")
        detector_id = method.detector_id
    detector_id = detector_id or detector_id_for_target(session.target.target_type)
    detector = detector_registry.get(detector_id)
    observations = detector.detect(session)
    output = output_path or session_path / "observations.json"
    write_json(output, observations.to_json_dict())
    payload = {
        "status": "ready" if observations.accepted_views() else "partial",
        "detector": detector_id,
        "method": resolved_method_id or None,
        "session": str(session_path),
        "output": str(output),
        "view_count": len(observations.views),
        "accepted_view_count": len(observations.accepted_views()),
        "image_size": list(observations.image_size),
    }
    return payload


def calibrate_run(args: argparse.Namespace) -> int:
    load_builtin_plugins()
    session = read_capture_session(Path(args.session))
    method_id = args.method or default_method_id_for_session(session.target.target_type, session.topology)
    method = method_registry.get(method_id)
    if method.topology != session.topology:
        raise ValueError(f"{method_id} requires {method.topology} observations, but session is {session.topology}")
    if method.target_id != session.target.target_id:
        raise ValueError(f"{method_id} expects target {method.target_id}, but session uses {session.target.target_id}")
    detector = detector_registry.get(method.detector_id)
    solver = solver_registry.get(method.solver_id)
    observations = detector.detect(session)
    calibration = solver.solve(observations)
    output_dir = Path(args.output) if args.output else Path("runs/calibrations") / f"{session.session_id}_{safe_id(method_id)}"
    output_dir.mkdir(parents=True, exist_ok=True)
    observations_path = output_dir / "observations.json"
    calibration_path = output_dir / "calibration.json"
    manifest_path = output_dir / "manifest.json"
    summary_path = output_dir / "summary.md"
    write_json(observations_path, observations.to_json_dict())
    write_json(calibration_path, calibration.to_json_dict())
    manifest = {
        "schema_version": 1,
        "status": str(calibration.status),
        "session": str(args.session),
        "method": method_id,
        "target": session.target.to_json_dict(),
        "detector": method.detector_id,
        "solver": method.solver_id,
        "artifacts": {
            "observations": str(observations_path),
            "calibration": str(calibration_path),
            "summary": str(summary_path),
        },
        "metrics": calibration.metrics,
    }
    write_json(manifest_path, manifest)
    summary_path.write_text(calibration_summary_markdown(manifest), encoding="utf-8")
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if str(calibration.status) in {"ready", "partial"} else 1


def compare_mono_run(args: argparse.Namespace) -> int:
    if args.session:
        return compare_mono_session_run(args)
    return compare_run(args, expected_topology="mono")


def compare_stereo_run(args: argparse.Namespace) -> int:
    return compare_run(args, expected_topology="stereo")


def compare_run(args: argparse.Namespace, expected_topology: str) -> int:
    if not args.config:
        raise ValueError(f"compare {expected_topology} requires --config")
    output = Path(args.output) if args.output else None
    result = run_experiment_config(Path(args.config), output)
    topology = str(result.dataset.get("topology", ""))
    if topology != expected_topology:
        raise ValueError(f"compare {expected_topology} requires a {expected_topology} config, got {topology or 'unknown'}")
    print(json.dumps(result.to_json_dict(), indent=2, sort_keys=True))
    return 0 if str(result.status) in {"ready", "partial"} else 1


def compare_mono_session_run(args: argparse.Namespace) -> int:
    load_builtin_plugins()
    session = read_capture_session(Path(args.session))
    if session.topology != "mono":
        raise ValueError(f"compare mono requires a mono session, got {session.topology}")
    method_ids = requested_method_ids(args.methods) or compatible_method_ids(session.target.target_id, "mono")
    output_dir = Path(args.output) if args.output else Path("runs/experiments") / f"{session.session_id}_mono_compare"
    artifact_dir = output_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    method_rows: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []
    for method_id in method_ids:
        method = method_registry.get(method_id)
        if method.topology != "mono":
            failures.append({"method": method_id, "reason": "method is not mono"})
            continue
        if method.target_id != session.target.target_id:
            failures.append({"method": method_id, "reason": f"method expects target {method.target_id}"})
            continue
        safe_method = safe_id(method_id)
        detector = detector_registry.get(method.detector_id)
        solver = solver_registry.get(method.solver_id)
        observations = detector.detect(session)
        calibration = solver.solve(observations)
        write_json(artifact_dir / f"{safe_method}_observations.json", observations.to_json_dict())
        write_json(artifact_dir / f"{safe_method}_calibration.json", calibration.to_json_dict())
        method_rows.append(
            {
                "method": method_id,
                "status": str(calibration.status),
                "metrics": {
                    **calibration.metrics,
                    "detection_success_rate": len(observations.accepted_views()) / max(1, len(observations.views)),
                },
            }
        )
    ready_rows = [row for row in method_rows if row["status"] == "ready"]
    rankings = rank_method_rows(ready_rows)
    result = ExperimentResult(
        experiment_id=f"{session.session_id}_mono_compare",
        run_id=output_dir.name,
        status=ArtifactStatus.READY if ready_rows and not failures else ArtifactStatus.PARTIAL,
        dataset={"source": session.source, "topology": "mono", "session": str(args.session), "target": session.target.target_id},
        methods=tuple(method_ids),
        metrics={"method_rows": method_rows},
        rankings=tuple(rankings),
        failures=tuple(failures),
        recommendation=str(rankings[0]["method"]) if rankings else None,
        caveats=("real-session comparison is target-compatible; methods for other targets are reported as failures",),
    )
    report_artifacts = write_experiment_report_artifacts(result, output_dir)
    prediction_artifact = write_prediction_report(result, output_dir)
    result = result_with_artifacts(result, output_dir, [*report_artifacts, prediction_artifact])
    write_json(output_dir / "result.json", result.to_json_dict())
    (output_dir / "summary.md").write_text(experiment_summary_markdown(result), encoding="utf-8")
    manifest = {
        "schema_version": 1,
        "status": str(result.status),
        "experiment_id": result.experiment_id,
        "run_dir": str(output_dir),
        "dataset": result.dataset,
        "methods": list(method_ids),
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
        "reports": report_artifacts,
        "prediction": "prediction.json",
        "root_artifacts": ["prediction.json", "review.html"],
    }
    write_json(output_dir / "manifest.json", manifest)
    write_yaml(
        output_dir / "config.yaml",
        {
            "id": result.experiment_id,
            "dataset": result.dataset,
            "methods": list(method_ids),
        },
    )
    print(json.dumps(result.to_json_dict(), indent=2, sort_keys=True))
    return 0 if str(result.status) in {"ready", "partial"} else 1


def hardware_validate_run(args: argparse.Namespace) -> int:
    result = validate_hardware_artifacts(
        probe_report_path=Path(args.probe_report) if args.probe_report else None,
        capture_dir=Path(args.capture),
        capture_audit_path=Path(args.capture_audit) if args.capture_audit else None,
        calibration_dir=Path(args.calibration) if args.calibration else None,
        comparison_dir=Path(args.comparison) if args.comparison else None,
        phase_dir=Path(args.phase) if args.phase else None,
        phase_comparison_dir=Path(args.phase_comparison) if args.phase_comparison else None,
        min_accepted_views=int(args.min_accepted_views),
        min_phase_views=int(args.min_phase_views),
    )
    if args.output:
        write_json(Path(args.output), result)
    if args.markdown_output:
        write_text(Path(args.markdown_output), hardware_validation_markdown(result))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["accepted"] else 1


def hardware_probe_run(args: argparse.Namespace) -> int:
    result = probe_hardware_environment()
    if args.output:
        write_json(Path(args.output), result)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["accepted"] else 1


def hardware_status_run(args: argparse.Namespace) -> int:
    status_output = Path(args.output) if args.output else Path("runs/experiments/hardware_status.json")
    status_markdown_output = Path(args.markdown_output) if args.markdown_output else status_output.with_suffix(".md")
    result = hardware_status_report(
        probe_report_path=Path(args.probe_report),
        capture_dir=Path(args.capture),
        capture_audit_path=Path(args.capture_audit),
        calibration_dir=Path(args.calibration),
        comparison_dir=Path(args.comparison),
        phase_dir=Path(args.phase),
        phase_comparison_dir=Path(args.phase_comparison),
        validation_output=Path(args.validation_output),
        evidence_output=Path(args.evidence_output),
        status_output=status_output,
        status_markdown_output=status_markdown_output,
        hardware_audit_output=Path(args.hardware_audit_output),
        hardware_audit_markdown_output=Path(args.hardware_audit_markdown_output),
        hardware_completion_output=Path(args.hardware_completion_output),
        hardware_completion_markdown_output=Path(args.hardware_completion_markdown_output),
        completion_audit_path=Path(args.completion_audit),
        completion_audit_output=Path(args.completion_audit_output),
        min_accepted_views=int(args.min_accepted_views),
        min_phase_views=int(args.min_phase_views),
    )
    if args.output:
        write_json(Path(args.output), result)
    if args.markdown_output:
        write_text(Path(args.markdown_output), hardware_status_markdown(result))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["accepted"] else 1


def hardware_evidence_run(args: argparse.Namespace) -> int:
    validation_path = Path(args.validation)
    result = json.loads(validation_path.read_text(encoding="utf-8"))
    if not isinstance(result, dict):
        raise ValueError(f"{validation_path} must contain a JSON object")
    status_path = Path(args.status) if args.status else None
    status_result = json.loads(status_path.read_text(encoding="utf-8")) if status_path is not None else None
    if status_result is not None and not isinstance(status_result, dict):
        raise ValueError(f"{status_path} must contain a JSON object")
    markdown = hardware_evidence_markdown(result, validation_path=validation_path, status_result=status_result, status_path=status_path)
    if args.output:
        write_text(Path(args.output), markdown)
    print(markdown)
    status_ok = True if status_result is None else status_result.get("accepted") is True
    return 0 if result.get("accepted") is True and status_ok else 1


def hardware_finalize_run(args: argparse.Namespace) -> int:
    validation_output = Path(args.validation_output)
    evidence_output = Path(args.evidence_output)
    status_output = Path(args.status_output)
    status_markdown_output = Path(args.status_markdown_output)
    audit_output = Path(args.hardware_audit_output)
    audit_markdown_output = Path(args.hardware_audit_markdown_output)
    hardware_completion_output = Path(args.hardware_completion_output)
    hardware_completion_markdown_output = Path(args.hardware_completion_markdown_output)
    completion_audit_path = Path(args.completion_audit)
    completion_audit_output = Path(args.completion_audit_output)
    validation_result = validate_hardware_artifacts(
        probe_report_path=Path(args.probe_report),
        capture_dir=Path(args.capture),
        capture_audit_path=Path(args.capture_audit),
        calibration_dir=Path(args.calibration),
        comparison_dir=Path(args.comparison),
        phase_dir=Path(args.phase),
        phase_comparison_dir=Path(args.phase_comparison),
        min_accepted_views=int(args.min_accepted_views),
        min_phase_views=int(args.min_phase_views),
    )
    write_json(validation_output, validation_result)
    write_text(validation_output.with_suffix(".md"), hardware_validation_markdown(validation_result))
    write_text(evidence_output, hardware_evidence_markdown(validation_result, validation_path=validation_output))
    status_result = hardware_status_report(
        probe_report_path=Path(args.probe_report),
        capture_dir=Path(args.capture),
        capture_audit_path=Path(args.capture_audit),
        calibration_dir=Path(args.calibration),
        comparison_dir=Path(args.comparison),
        phase_dir=Path(args.phase),
        phase_comparison_dir=Path(args.phase_comparison),
        validation_output=validation_output,
        evidence_output=evidence_output,
        status_output=status_output,
        status_markdown_output=status_markdown_output,
        hardware_audit_output=audit_output,
        hardware_audit_markdown_output=audit_markdown_output,
        hardware_completion_output=hardware_completion_output,
        hardware_completion_markdown_output=hardware_completion_markdown_output,
        completion_audit_path=completion_audit_path,
        completion_audit_output=completion_audit_output,
        min_accepted_views=int(args.min_accepted_views),
        min_phase_views=int(args.min_phase_views),
    )
    write_json(status_output, status_result)
    if status_result["accepted"]:
        write_text(
            evidence_output,
            hardware_evidence_markdown(
                validation_result,
                validation_path=validation_output,
                status_result=status_result,
                status_path=status_output,
            ),
        )
        status_result = hardware_status_report(
            probe_report_path=Path(args.probe_report),
            capture_dir=Path(args.capture),
            capture_audit_path=Path(args.capture_audit),
            calibration_dir=Path(args.calibration),
            comparison_dir=Path(args.comparison),
            phase_dir=Path(args.phase),
            phase_comparison_dir=Path(args.phase_comparison),
            validation_output=validation_output,
            evidence_output=evidence_output,
            status_output=status_output,
            status_markdown_output=status_markdown_output,
            hardware_audit_output=audit_output,
            hardware_audit_markdown_output=audit_markdown_output,
            hardware_completion_output=hardware_completion_output,
            hardware_completion_markdown_output=hardware_completion_markdown_output,
            completion_audit_path=completion_audit_path,
            completion_audit_output=completion_audit_output,
            min_accepted_views=int(args.min_accepted_views),
            min_phase_views=int(args.min_phase_views),
        )
        write_json(status_output, status_result)
    write_text(status_markdown_output, hardware_status_markdown(status_result))
    audit_result = validate_completion_audit_evidence(status_output, evidence_output)
    audit_result, updated_audit = completion_audit_update_result(audit_result, completion_audit_path, completion_audit_output)
    if updated_audit is not None:
        audit_result = write_completion_audit_output(completion_audit_output, updated_audit, audit_result)
    write_json(audit_output, audit_result)
    write_text(audit_markdown_output, completion_audit_markdown(audit_result))
    print(json.dumps(status_result, indent=2, sort_keys=True))
    return 0 if audit_result["accepted"] else 1


def hardware_audit_run(args: argparse.Namespace) -> int:
    result = validate_completion_audit_evidence(Path(args.status), Path(args.evidence))
    if args.completion_audit:
        completion_audit_path = Path(args.completion_audit)
        completion_audit_output = Path(args.completion_audit_output) if args.completion_audit_output else completion_audit_path
        result, updated_audit = completion_audit_update_result(result, completion_audit_path, completion_audit_output)
        if updated_audit is not None:
            result = write_completion_audit_output(completion_audit_output, updated_audit, result)
    if args.output:
        write_json(Path(args.output), result)
    if args.markdown_output:
        write_text(Path(args.markdown_output), completion_audit_markdown(result))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["accepted"] else 1


def hardware_complete_run(args: argparse.Namespace) -> int:
    result = validate_hardware_completion_bundle(
        status_path=Path(args.status),
        evidence_path=Path(args.evidence),
        hardware_audit_path=Path(args.hardware_audit),
        hardware_audit_markdown_path=Path(args.hardware_audit_markdown),
        completion_audit_path=Path(args.completion_audit),
    )
    result = write_hardware_completion_bundle_outputs(
        result,
        output_path=Path(args.output) if args.output else None,
        markdown_output_path=Path(args.markdown_output) if args.markdown_output else None,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["accepted"] else 1


def write_hardware_completion_bundle_outputs(
    result: dict[str, Any],
    output_path: Path | None,
    markdown_output_path: Path | None,
) -> dict[str, Any]:
    candidate = hardware_completion_bundle_output_result(
        result,
        output_path=output_path,
        json_check=completion_bundle_output_check("completion bundle json output written", output_path)
        if output_path is not None
        else None,
        markdown_output_path=markdown_output_path,
        markdown_check=completion_bundle_output_check("completion bundle markdown output written", markdown_output_path)
        if markdown_output_path is not None
        else None,
    )
    json_evidence: dict[str, Any] | None = None
    markdown_evidence: dict[str, Any] | None = None
    if output_path is not None:
        json_evidence = {"output": str(output_path)}
        try:
            write_json(output_path, candidate)
            json_evidence["final_readback_matches"] = json.loads(output_path.read_text(encoding="utf-8")) == candidate
        except (OSError, json.JSONDecodeError) as exc:
            json_evidence["final_readback_matches"] = False
            json_evidence["error"] = f"{output_path}: {exc}"
    if markdown_output_path is not None:
        markdown_evidence = {"output": str(markdown_output_path)}
        try:
            content = hardware_completion_bundle_markdown(candidate)
            write_text(markdown_output_path, content)
            markdown_evidence["final_readback_matches"] = markdown_output_path.read_text(encoding="utf-8") == content
        except OSError as exc:
            markdown_evidence["final_readback_matches"] = False
            markdown_evidence["error"] = f"{markdown_output_path}: {exc}"
    if (
        (json_evidence is None or json_evidence.get("final_readback_matches") is True)
        and (markdown_evidence is None or markdown_evidence.get("final_readback_matches") is True)
    ):
        return candidate
    final = hardware_completion_bundle_output_result(
        result,
        output_path=output_path,
        json_check=completion_bundle_output_check("completion bundle json output written", output_path, evidence=json_evidence)
        if output_path is not None
        else None,
        markdown_output_path=markdown_output_path,
        markdown_check=completion_bundle_output_check("completion bundle markdown output written", markdown_output_path, evidence=markdown_evidence)
        if markdown_output_path is not None
        else None,
    )
    if output_path is not None:
        try:
            write_json(output_path, final)
        except OSError:
            pass
    if markdown_output_path is not None:
        try:
            write_text(markdown_output_path, hardware_completion_bundle_markdown(final))
        except OSError:
            pass
    return final


def completion_bundle_output_check(
    name: str,
    path: Path | None,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    check_evidence = evidence if evidence is not None else {"output": str(path), "final_readback_matches": True}
    return {"name": name, "accepted": check_evidence.get("final_readback_matches") is True, "evidence": check_evidence}


def hardware_completion_bundle_output_result(
    result: dict[str, Any],
    output_path: Path | None,
    json_check: dict[str, Any] | None,
    markdown_output_path: Path | None,
    markdown_check: dict[str, Any] | None,
) -> dict[str, Any]:
    updated = {**result, "checks": list(result.get("checks", []))}
    if output_path is not None:
        updated["completion_bundle_output"] = str(output_path)
        updated["checks"].append(
            json_check
            if json_check is not None
            else {
                "name": "completion bundle json output written",
                "accepted": True,
                "evidence": {"output": str(output_path), "final_readback_matches": True},
            }
        )
    if markdown_output_path is not None:
        updated["completion_bundle_markdown_output"] = str(markdown_output_path)
        updated["checks"].append(
            markdown_check
            if markdown_check is not None
            else {
                "name": "completion bundle markdown output written",
                "accepted": True,
                "evidence": {"output": str(markdown_output_path), "final_readback_matches": True},
            }
        )
    updated["issue_count"] = sum(1 for item in updated["checks"] if not item.get("accepted"))
    updated["accepted"] = updated["issue_count"] == 0
    updated["status"] = "ready" if updated["accepted"] else "partial"
    return updated


def write_completion_audit_output(path: Path, content: str, result: dict[str, Any]) -> dict[str, Any]:
    updated = {**result, "checks": list(result.get("checks", []))}
    try:
        write_text(path, content)
        saved_content = path.read_text(encoding="utf-8")
        accepted = saved_content == content
        evidence: dict[str, Any] = {"output": str(path)}
        if not accepted:
            evidence["error"] = "written content differs from rendered completion audit"
    except OSError as exc:
        accepted = False
        evidence = {"output": str(path), "error": f"{path}: {exc}"}
    updated["checks"].append({"name": "completion audit output written", "accepted": accepted, "evidence": evidence})
    if accepted:
        updated["completion_audit_output"] = str(path)
        updated["completion_audit_updated"] = True
    else:
        updated["accepted"] = False
        updated["status"] = "partial"
        updated["completion_audit_updated"] = False
        updated["completion_audit_error"] = str(evidence.get("error", "completion audit output write failed"))
    updated["issue_count"] = sum(1 for item in updated["checks"] if not item["accepted"])
    return updated


def requested_method_ids(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def compatible_method_ids(target_id: str, topology: str) -> list[str]:
    return [
        method_id
        for method_id in method_registry.ids()
        if method_registry.get(method_id).topology == topology and method_registry.get(method_id).target_id == target_id
    ]


def detector_id_for_target(target_type: str) -> str:
    defaults = {
        "checkerboard": "checkerboard.opencv",
        "charuco": "charuco.opencv",
        "circle_grid": "circle_grid.opencv",
        "phase_screen": "phase.multifrequency_decode",
    }
    if target_type not in defaults:
        raise ValueError(f"no default detector for target type: {target_type}")
    return defaults[target_type]


def default_method_id_for_session(target_type: str, topology: str) -> str:
    defaults = {
        ("checkerboard", "mono"): "checkerboard.mono.opencv",
        ("checkerboard", "stereo"): "checkerboard.stereo.opencv",
        ("charuco", "mono"): "charuco.mono.opencv",
        ("charuco", "stereo"): "charuco.stereo.opencv",
        ("circle_grid", "mono"): "circle_grid.mono.opencv",
        ("phase_screen", "mono"): "phase.mono.reprojection.strict",
        ("phase_screen", "stereo"): "phase.stereo.reprojection.strict",
    }
    key = (target_type, topology)
    if key not in defaults:
        raise ValueError(f"no default method for target type {target_type} and topology {topology}")
    return defaults[key]


def safe_id(value: str) -> str:
    return value.replace(".", "_").replace(":", "_").replace("/", "_")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def calibration_summary_markdown(manifest: dict[str, object]) -> str:
    metrics = manifest.get("metrics", {})
    lines = [
        f"# Calibration {manifest['method']}",
        "",
        f"- status: {manifest['status']}",
        f"- session: {manifest['session']}",
        f"- detector: {manifest['detector']}",
        f"- solver: {manifest['solver']}",
        "",
        "## Metrics",
        "",
    ]
    if isinstance(metrics, dict):
        lines.extend(f"- {key}: {value}" for key, value in sorted(metrics.items()))
    lines.append("")
    return "\n".join(lines)


def package_export(args: argparse.Namespace) -> int:
    package = export_runtime_package(Path(args.run), Path(args.output))
    print(json.dumps(package.to_json_dict(), indent=2, sort_keys=True))
    return 0 if str(package.status) == "ready" else 1


def package_verify(args: argparse.Namespace) -> int:
    output = Path(args.output) if args.output else None
    result = verify_runtime_package(Path(args.package_dir), output)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("accepted") else 1
