from __future__ import annotations

import json
from pathlib import Path

import pytest

from camera_calib_lab.cli import main


EXPERIMENT_CONFIGS = (
    "experiments/definitions/synthetic_mono_smoke.yaml",
    "experiments/definitions/synthetic_stereo_smoke.yaml",
    "experiments/definitions/rendered_passive_mono_smoke.yaml",
    "experiments/definitions/rendered_passive_stereo_smoke.yaml",
    "experiments/definitions/phase_decode_smoke.yaml",
    "experiments/definitions/phase_photometric_precision.yaml",
    "experiments/definitions/phase_fullboard_photometric_route.yaml",
    "experiments/definitions/phase_route_p1_scorecard.yaml",
)


@pytest.mark.parametrize("config_path", EXPERIMENT_CONFIGS)
def test_experiment_run_writes_the_standard_artifact_contract(config_path: str, tmp_path: Path) -> None:
    output_dir = tmp_path / Path(config_path).stem

    exit_code = main(["experiment", "run", "--config", config_path, "--output", str(output_dir)])

    assert exit_code == 0
    for root_artifact in (
        "config.yaml",
        "manifest.json",
        "prediction.json",
        "result.json",
        "review.html",
        "summary.md",
    ):
        assert (output_dir / root_artifact).is_file(), root_artifact
    assert (output_dir / "artifacts").is_dir()

    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    summary = (output_dir / "summary.md").read_text(encoding="utf-8")

    assert manifest["schema_version"] == 1
    assert manifest["prediction"] == "prediction.json"
    assert set(manifest["root_artifacts"]) == {"prediction.json", "review.html"}
    assert {report["kind"] for report in manifest["reports"]} == {"html_review", "ranking_csv", "ranking_svg"}
    for report in manifest["reports"]:
        assert Path(report["path"]).is_file(), report

    assert result["schema_version"] == 1
    assert result["status"] == "ready"
    assert result["artifacts"]
    result_artifact_paths = {Path(artifact["path"]) for artifact in result["artifacts"]}
    assert output_dir / "prediction.json" in result_artifact_paths
    assert output_dir / "review.html" in result_artifact_paths
    assert output_dir / "artifacts" / "ranking.csv" in result_artifact_paths
    assert output_dir / "artifacts" / "ranking.svg" in result_artifact_paths
    assert all(path.is_file() for path in result_artifact_paths)

    assert f"# {result['experiment_id']}" in summary
    assert "## Artifacts" in summary
