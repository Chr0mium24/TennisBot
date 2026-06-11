from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from camera_calib_lab.experiments.runner import run_experiment_config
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

    experiment = subparsers.add_parser("experiment", help="Run config-driven experiments.")
    experiment_subparsers = experiment.add_subparsers(dest="experiment_command", required=True)
    run_experiment = experiment_subparsers.add_parser("run", help="Run an experiment definition.")
    run_experiment.add_argument("--config", required=True)
    run_experiment.add_argument("--output", default="")
    run_experiment.set_defaults(handler=experiment_run)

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


def experiment_run(args: argparse.Namespace) -> int:
    output = Path(args.output) if args.output else None
    result = run_experiment_config(Path(args.config), output)
    print(json.dumps(result.to_json_dict(), indent=2, sort_keys=True))
    return 0 if str(result.status) in {"ready", "partial"} else 1
