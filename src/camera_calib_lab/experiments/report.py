from __future__ import annotations

from camera_calib_lab.contracts.experiment import ExperimentResult


def experiment_summary_markdown(result: ExperimentResult) -> str:
    return f"# {result.experiment_id}\n\n- status: {result.status}\n- run: {result.run_id}\n"
