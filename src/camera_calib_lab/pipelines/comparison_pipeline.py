from __future__ import annotations

from pathlib import Path
from typing import Any

from camera_calib_lab.contracts.experiment import ExperimentResult
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.experiments.report import experiment_summary_markdown
from camera_calib_lab.experiments.runner import (
    rank_method_rows,
    result_with_artifacts,
    run_experiment_config,
    write_experiment_report_artifacts,
    write_prediction_report,
)
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.io.session_io import read_capture_session
from camera_calib_lab.io.yaml_io import write_yaml
from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry
from camera_calib_lab.registries.solvers import solver_registry


PIPELINE = "comparison"


def run_comparison_config(config_path: Path, output_dir: Path | None, expected_topology: str) -> dict[str, Any]:
    result = run_experiment_config(config_path, output_dir)
    topology = str(result.dataset.get("topology", ""))
    if topology != expected_topology:
        raise ValueError(f"compare {expected_topology} requires a {expected_topology} config, got {topology or 'unknown'}")
    return result.to_json_dict()


def run_mono_session_comparison(
    session_path: Path,
    output_dir: Path | None = None,
    method_ids: tuple[str, ...] = (),
) -> dict[str, Any]:
    load_builtin_plugins()
    session = read_capture_session(session_path)
    if session.topology != "mono":
        raise ValueError(f"compare mono requires a mono session, got {session.topology}")
    requested_methods = method_ids or tuple(compatible_method_ids(session.target.target_id, "mono"))
    output = output_dir or Path("runs/experiments") / f"{session.session_id}_mono_compare"
    artifact_dir = output / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    method_rows: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []
    for method_id in requested_methods:
        method = method_registry.get(method_id)
        if method.topology != "mono":
            failures.append({"method": method_id, "reason": "method is not mono"})
            continue
        if method.target_id != session.target.target_id:
            failures.append({"method": method_id, "reason": f"method expects target {method.target_id}"})
            continue
        safe_method = safe_id(method_id)
        detector = detector_registry.get(method.detector_id)
        solver = solver_registry.get(method.solver_id)
        observations = detector.detect(session)
        calibration = solver.solve(observations)
        write_json(artifact_dir / f"{safe_method}_observations.json", observations.to_json_dict())
        write_json(artifact_dir / f"{safe_method}_calibration.json", calibration.to_json_dict())
        method_rows.append(
            {
                "method": method_id,
                "status": str(calibration.status),
                "metrics": {
                    **calibration.metrics,
                    "detection_success_rate": len(observations.accepted_views()) / max(1, len(observations.views)),
                },
            }
        )
    ready_rows = [row for row in method_rows if row["status"] == "ready"]
    rankings = rank_method_rows(ready_rows)
    result = ExperimentResult(
        experiment_id=f"{session.session_id}_mono_compare",
        run_id=output.name,
        status=ArtifactStatus.READY if ready_rows and not failures else ArtifactStatus.PARTIAL,
        dataset={"source": session.source, "topology": "mono", "session": str(session_path), "target": session.target.target_id},
        methods=tuple(requested_methods),
        metrics={"method_rows": method_rows},
        rankings=tuple(rankings),
        failures=tuple(failures),
        recommendation=str(rankings[0]["method"]) if rankings else None,
        caveats=("real-session comparison is target-compatible; methods for other targets are reported as failures",),
    )
    report_artifacts = write_experiment_report_artifacts(result, output)
    prediction_artifact = write_prediction_report(result, output)
    result = result_with_artifacts(result, output, [*report_artifacts, prediction_artifact])
    write_json(output / "result.json", result.to_json_dict())
    (output / "summary.md").write_text(experiment_summary_markdown(result), encoding="utf-8")
    manifest = {
        "schema_version": 1,
        "status": str(result.status),
        "experiment_id": result.experiment_id,
        "run_dir": str(output),
        "dataset": result.dataset,
        "methods": list(requested_methods),
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
        "reports": report_artifacts,
        "prediction": "prediction.json",
        "root_artifacts": ["prediction.json", "review.html"],
    }
    write_json(output / "manifest.json", manifest)
    write_yaml(
        output / "config.yaml",
        {
            "id": result.experiment_id,
            "dataset": result.dataset,
            "methods": list(requested_methods),
        },
    )
    return result.to_json_dict()


def requested_method_ids(raw: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def compatible_method_ids(target_id: str, topology: str) -> list[str]:
    return [
        method_id
        for method_id in method_registry.ids()
        if method_registry.get(method_id).topology == topology and method_registry.get(method_id).target_id == target_id
    ]


def safe_id(value: str) -> str:
    return value.replace(".", "_").replace(":", "_").replace("/", "_")
