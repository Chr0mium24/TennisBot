from __future__ import annotations

import argparse
import json
from pathlib import Path

from camera_calib_lab.pipelines.capture_pipeline import (
    audit_capture_session_path,
    audit_phase_photometric_session_path,
    run_passive_capture_from_config,
    run_passive_capture_gui_from_config,
    run_phase_capture_gui_from_config,
)
from camera_calib_lab.pipelines.detection_pipeline import run_detection_on_session


COMMAND_GROUP = "capture"


def configure_capture(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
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
    audit_phase_capture = capture_subparsers.add_parser("audit-phase", help="Audit phase capture photometric quality.")
    audit_phase_capture.add_argument("--session", required=True)
    audit_phase_capture.add_argument("--output", default="")
    audit_phase_capture.set_defaults(handler=capture_audit_phase)
    detect_capture = capture_subparsers.add_parser("detect", help="Run the configured detector on a captured session.")
    detect_capture.add_argument("--session", required=True)
    detect_capture.add_argument("--detector", default="")
    detect_capture.add_argument("--output", default="")
    detect_capture.set_defaults(handler=capture_detect)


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
    manifest = run_passive_capture_gui_from_config(
        config_path=Path(args.config),
        output_path=Path(args.output) if args.output else None,
        view_count=int(args.views),
        device=args.device,
        dry_run=bool(args.dry_run),
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") == "ready" else 1


def capture_phase_gui(args: argparse.Namespace) -> int:
    manifest = run_phase_capture_gui_from_config(
        config_path=Path(args.config),
        output_path=Path(args.output) if args.output else None,
        view_count=int(args.views),
        device=args.device,
        assets_only=bool(args.assets_only),
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") == "ready" else 1


def capture_audit(args: argparse.Namespace) -> int:
    result = audit_capture_session_path(
        session_path=Path(args.session),
        output_path=Path(args.output) if args.output else None,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("status") == "ready" else 1


def capture_audit_phase(args: argparse.Namespace) -> int:
    result = audit_phase_photometric_session_path(
        session_path=Path(args.session),
        output_path=Path(args.output) if args.output else None,
    )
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
