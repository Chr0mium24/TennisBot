from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.cli import main


def test_phase_photometric_precision_experiment_ranks_defocus_candidate(tmp_path: Path) -> None:
    output_dir = tmp_path / "phase_photometric_precision"

    exit_code = main(
        [
            "experiment",
            "run",
            "--config",
            "experiments/definitions/phase_photometric_precision.yaml",
            "--output",
            str(output_dir),
        ]
    )

    assert exit_code == 0
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    rows = {row["method"]: row for row in result["metrics"]["method_rows"]}
    direct = rows["phase.mono.reprojection.strict"]["metrics"]
    photometric = rows["phase.mono.photometric_candidate_reprojection"]["metrics"]

    assert result["recommendation"] == "phase.mono.photometric_candidate_reprojection"
    assert photometric["roi_center_rms_px"] < direct["roi_center_rms_px"]
    assert photometric["roi_center_rms_px"] < 0.001
    assert photometric["selected_candidate_counts"] == {"elliptic:3.5": 8}
    assert (output_dir / "artifacts" / "phase_mono_photometric_candidate_reprojection_samples.json").is_file()
