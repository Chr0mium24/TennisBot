from __future__ import annotations

import argparse
import json
from pathlib import Path

from camera_calib_lab.pipelines.detection_pipeline import run_detection_on_session
from camera_calib_lab.pipelines.phase_debug_pipeline import run_phase_debug


COMMAND_GROUP = "detect"


def configure_detect(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    detect = subparsers.add_parser("detect", help="Run detector plugins on captured sessions.")
    detect_subparsers = detect.add_subparsers(dest="detect_command", required=True)
    run_detection = detect_subparsers.add_parser("run", help="Run a detector or method detector on a captured session.")
    run_detection.add_argument("--session", required=True)
    run_detection.add_argument("--detector", default="")
    run_detection.add_argument("--method", default="")
    run_detection.add_argument("--output", default="")
    run_detection.set_defaults(handler=detect_run)
    phase_debug = detect_subparsers.add_parser("phase-debug", help="Write phase detector debug overlays and per-point diagnostics.")
    phase_debug.add_argument("--session", required=True)
    phase_debug.add_argument("--detector", default="")
    phase_debug.add_argument("--method", default="")
    phase_debug.add_argument("--output", required=True)
    phase_debug.set_defaults(handler=detect_phase_debug)


def detect_run(args: argparse.Namespace) -> int:
    payload = run_detection_on_session(
        session_path=Path(args.session),
        output_path=Path(args.output) if args.output else None,
        detector_id=str(args.detector or ""),
        method_id=str(args.method or ""),
    )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload["status"] in {"ready", "partial"} else 1


def detect_phase_debug(args: argparse.Namespace) -> int:
    payload = run_phase_debug(
        session_path=Path(args.session),
        output_dir=Path(args.output),
        detector_id=str(args.detector or ""),
        method_id=str(args.method or ""),
    )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload["status"] in {"ready", "partial"} else 1
