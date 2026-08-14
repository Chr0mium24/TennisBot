from __future__ import annotations

import argparse
import json
from pathlib import Path

from camera_calib_lab.pipelines.experiment_pipeline import run_configured_experiment


COMMAND_GROUP = "experiment"


def configure_experiment(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    experiment = subparsers.add_parser("experiment", help="Run config-driven experiments.")
    experiment_subparsers = experiment.add_subparsers(dest="experiment_command", required=True)
    run_experiment = experiment_subparsers.add_parser("run", help="Run an experiment definition.")
    run_experiment.add_argument("--config", required=True)
    run_experiment.add_argument("--output", default="")
    run_experiment.set_defaults(handler=experiment_run)


def experiment_run(args: argparse.Namespace) -> int:
    output = Path(args.output) if args.output else None
    result = run_configured_experiment(Path(args.config), output)
    print(json.dumps(result.to_json_dict(), indent=2, sort_keys=True))
    return 0 if str(result.status) in {"ready", "partial"} else 1
