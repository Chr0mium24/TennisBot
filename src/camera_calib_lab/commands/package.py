from __future__ import annotations

import argparse
import json
from pathlib import Path

from camera_calib_lab.pipelines.package_pipeline import export_package_from_run, verify_package_dir


COMMAND_GROUP = "package"


def configure_package(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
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


def package_export(args: argparse.Namespace) -> int:
    package = export_package_from_run(Path(args.run), Path(args.output))
    print(json.dumps(package, indent=2, sort_keys=True))
    return 0 if str(package.get("status")) == "ready" else 1


def package_verify(args: argparse.Namespace) -> int:
    output = Path(args.output) if args.output else None
    result = verify_package_dir(Path(args.package_dir), output)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("accepted") else 1
