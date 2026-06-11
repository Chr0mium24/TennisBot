from __future__ import annotations

from pathlib import Path

from camera_calib_lab.contracts.experiment import ExperimentResult
from camera_calib_lab.experiments.runner import run_experiment_config


PIPELINE = "experiment"


def run_configured_experiment(config_path: Path, output_path: Path | None = None) -> ExperimentResult:
    return run_experiment_config(config_path, output_path)
