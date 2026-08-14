from __future__ import annotations

import argparse
import json
from pathlib import Path

from camera_calib_lab.pipelines.calibration_pipeline import run_calibration_session


COMMAND_GROUP = "calibrate"


def configure_calibrate(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    calibrate = subparsers.add_parser("calibrate", help="Run calibration from a captured session.")
    calibrate_subparsers = calibrate.add_subparsers(dest="calibrate_command", required=True)
    run_calibration = calibrate_subparsers.add_parser("run", help="Detect and solve a captured session with a method.")
    run_calibration.add_argument("--session", required=True)
    run_calibration.add_argument("--method", default="")
    run_calibration.add_argument("--output", default="")
    run_calibration.set_defaults(handler=calibrate_run)


def calibrate_run(args: argparse.Namespace) -> int:
    manifest = run_calibration_session(
        session_path=Path(args.session),
        output_dir=Path(args.output) if args.output else None,
        method_id=str(args.method or ""),
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if str(manifest.get("status")) in {"ready", "partial"} else 1
