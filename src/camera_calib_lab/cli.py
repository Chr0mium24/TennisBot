from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from camera_calib_lab.capture.audit import audit_capture_session
from camera_calib_lab.capture.passive_session import PassiveCaptureRequest, run_passive_capture
from camera_calib_lab.contracts.camera import CameraSpec
from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.experiments.runner import run_experiment_config
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.io.session_io import read_capture_session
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
from camera_calib_lab.io.yaml_io import read_yaml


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

    capture = subparsers.add_parser("capture", help="Capture local calibration sessions.")
    capture_subparsers = capture.add_subparsers(dest="capture_command", required=True)
    passive_capture = capture_subparsers.add_parser("passive", help="Capture a passive mono calibration session.")
    passive_capture.add_argument("--config", required=True)
    passive_capture.add_argument("--output", default="")
    passive_capture.add_argument("--views", type=int, default=0)
    passive_capture.add_argument("--device", default="")
    passive_capture.add_argument("--dry-run", action="store_true")
    passive_capture.set_defaults(handler=capture_passive)
    audit_capture = capture_subparsers.add_parser("audit", help="Audit a captured session folder.")
    audit_capture.add_argument("--session", required=True)
    audit_capture.add_argument("--output", default="")
    audit_capture.set_defaults(handler=capture_audit)
    detect_capture = capture_subparsers.add_parser("detect", help="Run the configured detector on a captured session.")
    detect_capture.add_argument("--session", required=True)
    detect_capture.add_argument("--detector", default="")
    detect_capture.add_argument("--output", default="")
    detect_capture.set_defaults(handler=capture_detect)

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


def experiment_run(args: argparse.Namespace) -> int:
    output = Path(args.output) if args.output else None
    result = run_experiment_config(Path(args.config), output)
    print(json.dumps(result.to_json_dict(), indent=2, sort_keys=True))
    return 0 if str(result.status) in {"ready", "partial"} else 1


def capture_passive(args: argparse.Namespace) -> int:
    load_builtin_plugins()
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


def capture_audit(args: argparse.Namespace) -> int:
    session = read_capture_session(Path(args.session))
    result = audit_capture_session(session)
    if args.output:
        write_json(Path(args.output), result)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("status") == "ready" else 1


def capture_detect(args: argparse.Namespace) -> int:
    load_builtin_plugins()
    session = read_capture_session(Path(args.session))
    detector_id = args.detector or detector_id_for_target(session.target.target_type)
    detector = detector_registry.get(detector_id)
    observations = detector.detect(session)
    output = Path(args.output) if args.output else Path(args.session) / "observations.json"
    write_json(output, observations.to_json_dict())
    payload = {
        "status": "ready" if observations.accepted_views() else "partial",
        "detector": detector_id,
        "session": str(args.session),
        "output": str(output),
        "view_count": len(observations.views),
        "accepted_view_count": len(observations.accepted_views()),
        "image_size": list(observations.image_size),
    }
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload["status"] in {"ready", "partial"} else 1


def detector_id_for_target(target_type: str) -> str:
    defaults = {
        "checkerboard": "checkerboard.opencv",
        "charuco": "charuco.opencv",
        "phase_screen": "phase.multifrequency_decode",
    }
    if target_type not in defaults:
        raise ValueError(f"no default detector for target type: {target_type}")
    return defaults[target_type]


def package_export(args: argparse.Namespace) -> int:
    package = export_runtime_package(Path(args.run), Path(args.output))
    print(json.dumps(package.to_json_dict(), indent=2, sort_keys=True))
    return 0 if str(package.status) == "ready" else 1


def package_verify(args: argparse.Namespace) -> int:
    output = Path(args.output) if args.output else None
    result = verify_runtime_package(Path(args.package_dir), output)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("accepted") else 1
