from __future__ import annotations

import argparse
import json
from pathlib import Path

from camera_calib_lab.pipelines.comparison_pipeline import (
    requested_method_ids,
    run_comparison_config,
    run_mono_session_comparison,
)


COMMAND_GROUP = "compare"


def configure_compare(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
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
