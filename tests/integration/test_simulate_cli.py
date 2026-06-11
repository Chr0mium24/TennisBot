from __future__ import annotations

import json
from pathlib import Path

import pytest

from camera_calib_lab.cli import main


def test_top_level_help_lists_simulate(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    assert "simulate" in capsys.readouterr().out


def test_simulate_session_writes_synthetic_artifacts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output_dir = tmp_path / "synthetic_session"

    exit_code = main(
        [
            "simulate",
            "session",
            "--config",
            "experiments/presets/synthetic_fast.yaml",
            "--output",
            str(output_dir),
        ]
    )

    assert exit_code == 0
    manifest = json.loads(capsys.readouterr().out)
    assert manifest["status"] == "ready"
    assert manifest["simulator"] == "synthetic.session"
    assert manifest["topology"] == "mono"
    assert manifest["artifacts"]["observations"].endswith("observations.json")
    assert (output_dir / "config.yaml").exists()
    assert (output_dir / "manifest.json").exists()
    assert (output_dir / "observations.json").exists()
    assert (output_dir / "ground_truth.json").exists()
    assert (output_dir / "summary.md").exists()

    observations = json.loads((output_dir / "observations.json").read_text(encoding="utf-8"))
    assert observations["observation_id"] == "synthetic.session:mono"
    assert observations["topology"] == "mono"
    assert len(observations["views"]) == 4
    ground_truth = json.loads((output_dir / "ground_truth.json").read_text(encoding="utf-8"))
    assert "camera_matrix" in ground_truth
