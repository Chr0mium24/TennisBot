from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_phase_route_p1_scorecard_experiment_writes_p1_artifacts(tmp_path: Path) -> None:
    output_dir = tmp_path / "phase_route_p1_scorecard"

    exit_code = main(
        [
            "experiment",
            "run",
            "--config",
            "experiments/definitions/phase_route_p1_scorecard.yaml",
            "--output",
            str(output_dir),
        ]
    )

    assert exit_code == 0
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    p1 = json.loads((output_dir / "artifacts" / "phase_route_p1_scorecard.json").read_text(encoding="utf-8"))

    assert result["status"] == "ready"
    assert p1["accepted"] is True
    assert {gate["name"] for gate in p1["gates"]} == {
        "p0_scorecard_ready",
        "degradation_gates_ready",
        "capture_corner_report_ready",
        "real_phase_adapter_ready",
        "passive_sensitivity_ready",
    }
    for artifact_name in (
        "phase_route_p1_degradation_gates.json",
        "phase_route_p1_corner_report.json",
        "phase_route_p1_real_phase_adapter.json",
        "phase_route_p1_passive_sensitivity.json",
        "phase_route_p1_rms_summary.json",
    ):
        assert (output_dir / "artifacts" / artifact_name).is_file()
