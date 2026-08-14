from __future__ import annotations

from pathlib import Path
from typing import Any

from camera_calib_lab.contracts.experiment import ExperimentResult
from camera_calib_lab.contracts.session import CaptureSession
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.experiments.runner import run_experiment_config
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.io.session_io import read_capture_session
from camera_calib_lab.io.yaml_io import read_yaml, write_yaml
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.simulators import simulator_registry
from camera_calib_lab.simulation.prediction import prediction_report_from_result


PIPELINE = "simulation"


def run_simulation_session(config_path: Path, output_dir: Path) -> dict[str, Any]:
    raw_config = read_yaml(config_path)
    simulation_config = simulation_session_config(raw_config)
    load_builtin_plugins()
    simulator = simulator_registry.get(str(simulation_config.get("simulator", "synthetic.session")))
    result = simulator.simulate(simulation_config)
    status = str(result.get("status", "blocked"))

    output_dir.mkdir(parents=True, exist_ok=True)
    config_output = output_dir / "config.yaml"
    observations_output = output_dir / "observations.json"
    ground_truth_output = output_dir / "ground_truth.json"
    manifest_output = output_dir / "manifest.json"
    summary_output = output_dir / "summary.md"

    write_yaml(config_output, raw_config)
    write_json(observations_output, dict(result.get("observations", {})))
    write_json(ground_truth_output, dict(result.get("ground_truth", {})))
    manifest = {
        "schema_version": 1,
        "status": status,
        "simulator": simulator.id,
        "source_config": str(config_path),
        "output_dir": str(output_dir),
        "topology": simulation_config.get("topology"),
        "target_type": simulation_config.get("target_type"),
        "artifacts": {
            "config": str(config_output),
            "observations": str(observations_output),
            "ground_truth": str(ground_truth_output),
            "summary": str(summary_output),
        },
        "simulation_config": simulation_config,
    }
    write_json(manifest_output, manifest)
    summary_output.write_text(simulation_session_summary(manifest), encoding="utf-8")
    return manifest


def run_simulation_experiment(config_path: Path, output_dir: Path, expected_experiment_id: str) -> dict[str, Any]:
    raw_config = read_yaml(config_path)
    experiment_id = str(raw_config.get("id", ""))
    if experiment_id != expected_experiment_id:
        raise ValueError(f"expected {expected_experiment_id} config, got {experiment_id or 'unknown'}")
    result = run_experiment_config(config_path, output_dir)
    return result.to_json_dict()


def run_session_prediction(session_dir: Path, output_dir: Path) -> dict[str, Any]:
    session = read_capture_session(session_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    observations_path = session_dir / "observations.json"
    observations = read_optional_json(observations_path)
    method_id = prediction_method_id(session)
    metrics = session_prediction_metrics(session, observations)
    result = ExperimentResult(
        experiment_id=f"{session.session_id}_prediction",
        run_id=output_dir.name,
        status=ArtifactStatus.PARTIAL,
        dataset={
            "source": session.source,
            "topology": session.topology,
            "session": str(session_dir),
            "target": session.target.target_id,
            "prediction_source": "observations" if observations else "session_metadata",
        },
        methods=(method_id,),
        metrics={
            "method_rows": [
                {
                    "method": method_id,
                    "status": "partial" if metrics["accepted_views"] else "blocked",
                    "metrics": metrics,
                }
            ]
        },
        caveats=("prediction uses saved session metadata and optional observations; it does not invent a calibration result",),
    )
    report = prediction_report_from_result(result)
    manifest = {
        "schema_version": 1,
        "status": "ready",
        "session": str(session_dir),
        "output_dir": str(output_dir),
        "prediction_source": result.dataset["prediction_source"],
        "artifacts": {
            "manifest": str(output_dir / "manifest.json"),
            "prediction": str(output_dir / "prediction.json"),
            "summary": str(output_dir / "summary.md"),
        },
    }
    write_json(output_dir / "prediction.json", report)
    write_json(output_dir / "manifest.json", manifest)
    (output_dir / "summary.md").write_text(session_prediction_summary(session, report), encoding="utf-8")
    return manifest


def simulation_session_config(raw_config: dict[str, Any]) -> dict[str, Any]:
    dataset = raw_config.get("dataset", raw_config)
    if not isinstance(dataset, dict):
        raise ValueError("simulation session config must be a mapping or contain a dataset mapping")
    image_size = dataset.get("image_size", raw_config.get("image_size", (640, 480)))
    if not isinstance(image_size, (list, tuple)) or len(image_size) != 2:
        raise ValueError("simulation image_size must be a two-item sequence")
    topology = str(dataset.get("topology", raw_config.get("topology", "mono")))
    target_type = normalize_target_type(str(dataset.get("target_type", dataset.get("target", raw_config.get("target_type", "checkerboard")))))
    view_count = int(dataset.get("view_count", raw_config.get("view_count", 8)))
    config = {
        "simulator": str(dataset.get("simulator", raw_config.get("simulator", "synthetic.session"))),
        "topology": topology,
        "target_type": target_type,
        "image_size": [int(image_size[0]), int(image_size[1])],
        "seed": int(dataset.get("seed", raw_config.get("seed", 20260611))),
        "noise_px": float(dataset.get("noise_px", raw_config.get("noise_px", noise_px_from_level(str(raw_config.get("noise_level", "low")))))),
    }
    if topology == "stereo":
        config["pair_count"] = int(dataset.get("pair_count", raw_config.get("pair_count", view_count)))
        config["baseline_m"] = float(dataset.get("baseline_m", raw_config.get("baseline_m", 0.08)))
    else:
        config["view_count"] = view_count
    return config


def normalize_target_type(value: str) -> str:
    aliases = {
        "checkerboard.board": "checkerboard",
        "charuco.board": "charuco",
        "circle_grid.board": "circle_grid",
        "phase.screen": "phase_screen",
    }
    return aliases.get(value, value)


def noise_px_from_level(level: str) -> float:
    return {
        "none": 0.0,
        "low": 0.05,
        "medium": 0.15,
        "high": 0.35,
    }.get(level, 0.05)


def simulation_session_summary(manifest: dict[str, Any]) -> str:
    return "\n".join(
        [
            "# Simulation Session",
            "",
            f"- status: {manifest['status']}",
            f"- simulator: {manifest['simulator']}",
            f"- topology: {manifest['topology']}",
            f"- target_type: {manifest['target_type']}",
            f"- observations: {manifest['artifacts']['observations']}",
            f"- ground_truth: {manifest['artifacts']['ground_truth']}",
            "",
        ]
    )


def read_optional_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    import json

    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return payload


def prediction_method_id(session: CaptureSession) -> str:
    by_target = {
        ("checkerboard.board", "mono"): "checkerboard.mono.opencv",
        ("checkerboard.board", "stereo"): "checkerboard.stereo.opencv",
        ("charuco.board", "mono"): "charuco.mono.opencv",
        ("charuco.board", "stereo"): "charuco.stereo.opencv",
        ("circle_grid.board", "mono"): "circle_grid.mono.opencv",
        ("phase.screen", "mono"): "phase.mono.reprojection.strict",
        ("phase.screen", "stereo"): "phase.stereo.reprojection.strict",
    }
    return by_target.get((session.target.target_id, session.topology), f"{session.target.target_id}.{session.topology}.prediction")


def session_prediction_metrics(session: CaptureSession, observations: dict[str, Any] | None) -> dict[str, Any]:
    if observations is not None:
        views = observations.get("views", [])
        if not isinstance(views, list):
            views = []
        accepted = [view for view in views if isinstance(view, dict) and view.get("accepted", True)]
        point_count = sum(len(view.get("image_points", [])) for view in accepted if isinstance(view, dict))
        return {
            "accepted_views": len(accepted),
            "view_count": len(views),
            "point_count": point_count,
            "detection_success_rate": len(accepted) / max(1, len(views)),
        }
    frame_count = len(session.frames)
    complete_phase_sequences = sum(1 for frame in session.frames if frame.frame_role == "phase_sequence" and frame.frame_paths)
    return {
        "accepted_views": frame_count,
        "view_count": frame_count,
        "point_count": 0,
        "detection_success_rate": 1.0 if frame_count else 0.0,
        "complete_phase_sequences": complete_phase_sequences,
    }


def session_prediction_summary(session: CaptureSession, report: dict[str, Any]) -> str:
    recommendations = "\n".join(f"- {item}" for item in report.get("recommendations", []))
    return "\n".join(
        [
            "# Session Prediction",
            "",
            f"- session: {session.session_id}",
            f"- target: {session.target.target_id}",
            f"- topology: {session.topology}",
            f"- best_method: {report.get('best_method')}",
            f"- readiness_score: {report.get('overall_readiness_score')}",
            f"- failure_probability: {report.get('overall_failure_probability')}",
            "",
            "## Recommendations",
            "",
            recommendations,
            "",
        ]
    )
