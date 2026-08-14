from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_phase_fullboard_photometric_experiment_writes_route_result(tmp_path: Path) -> None:
    output_dir = tmp_path / "phase_fullboard_photometric_route"

    exit_code = main(
        [
            "experiment",
            "run",
            "--config",
            "experiments/definitions/phase_fullboard_photometric_route.yaml",
            "--output",
            str(output_dir),
        ]
    )

    assert exit_code == 0
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    rows = {row["method"]: row for row in result["metrics"]["method_rows"]}
    strict = rows["phase.mono.reprojection.strict"]["metrics"]
    photometric = rows["phase.mono.photometric_candidate_reprojection"]["metrics"]

    assert result["status"] == "ready"
    assert result["recommendation"] == "phase.mono.photometric_candidate_reprojection"
    assert photometric["fullboard_center_rms_px"] < strict["fullboard_center_rms_px"]
    assert photometric["fullboard_residual_rms"] < strict["fullboard_residual_rms"]
    assert photometric["grid_validation_image_rms_px"] < 0.5
    artifact = output_dir / "artifacts" / "phase_mono_photometric_candidate_reprojection_phase_fullboard_photometric_result.json"
    assert artifact.is_file()
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    assert payload["accepted"] is True
    assert payload["schema_version"] == 1
