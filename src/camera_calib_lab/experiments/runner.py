from __future__ import annotations

from camera_calib_lab.contracts.experiment import ExperimentResult
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.experiments.config import ExperimentConfig


def dry_run_experiment(config: ExperimentConfig, run_id: str) -> ExperimentResult:
    return ExperimentResult(
        experiment_id=config.experiment_id,
        run_id=run_id,
        status=ArtifactStatus.BLOCKED,
        dataset=config.dataset,
        methods=config.methods,
        metrics={},
        caveats=("experiment runner skeleton is not implemented yet",),
    )
