from __future__ import annotations

import argparse
import json
from pathlib import Path

from camera_calib_lab.pipelines.simulation_pipeline import (
    run_session_prediction,
    run_simulation_experiment,
    run_simulation_session,
)


COMMAND_GROUP = "simulate"


def configure_simulate(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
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
