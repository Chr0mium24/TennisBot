from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from camera_calib_lab.contracts.experiment import ExperimentArtifact, ExperimentResult
from camera_calib_lab.contracts.observations import ObservationSet, ObservationView
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.experiments.config import ExperimentConfig, experiment_config_from_mapping
from camera_calib_lab.experiments.report import experiment_summary_markdown
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.io.yaml_io import read_yaml, write_yaml
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry
from camera_calib_lab.registries.solvers import solver_registry
from camera_calib_lab.registries.targets import target_registry
from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.contracts.camera import CameraSpec
from camera_calib_lab.contracts.session import CaptureSession, FrameSet
from camera_calib_lab.reports.html_review import write_experiment_review_html
from camera_calib_lab.reports.plots import write_ranking_artifacts
from camera_calib_lab.simulation.render_passive import render_camera_model_passive_stereo_views, render_camera_model_passive_views
from camera_calib_lab.simulation.render_phase import write_warped_phase_assets
from camera_calib_lab.simulation.prediction import prediction_report_from_result
from camera_calib_lab.simulation.synthetic_session import synthetic_mono_observations, synthetic_stereo_observations
from camera_calib_lab.targets.phase.assets import write_phase_assets


def dry_run_experiment(config: ExperimentConfig, run_id: str) -> ExperimentResult:
    return ExperimentResult(
        experiment_id=config.experiment_id,
        run_id=run_id,
        status=ArtifactStatus.BLOCKED,
        dataset=config.dataset,
        methods=config.methods,
        metrics={},
        caveats=("dataset source/topology is outside the current runner support matrix",),
    )


def run_experiment_config(config_path: Path, output_dir: Path | None = None) -> ExperimentResult:
    raw_config = read_yaml(config_path)
    config = experiment_config_from_mapping(raw_config)
    run_dir = output_dir or Path(str(config.outputs.get("run_dir") or f"runs/experiments/{config.experiment_id}"))
    run_dir.mkdir(parents=True, exist_ok=True)

    if config.dataset.get("source") == "synthetic" and config.dataset.get("topology") == "mono":
        result, manifest = run_synthetic_mono_experiment(config, run_dir)
    elif config.dataset.get("source") == "synthetic" and config.dataset.get("topology") == "stereo":
        result, manifest = run_synthetic_stereo_experiment(config, run_dir)
    elif config.dataset.get("source") == "synthetic_rendered" and config.dataset.get("topology") == "mono":
        result, manifest = run_rendered_passive_mono_experiment(config, run_dir)
    elif config.dataset.get("source") == "synthetic_rendered" and config.dataset.get("topology") == "stereo":
        result, manifest = run_rendered_passive_stereo_experiment(config, run_dir)
    elif config.dataset.get("source") == "synthetic_phase" and config.dataset.get("topology") == "mono":
        result, manifest = run_synthetic_phase_decode_experiment(config, run_dir)
    else:
        result = dry_run_experiment(config, run_id=run_dir.name)
        manifest = {
            "status": "blocked",
            "reason": "supported sources: synthetic mono/stereo, synthetic_rendered mono/stereo, synthetic_phase mono",
        }

    write_yaml(run_dir / "config.yaml", raw_config)
    report_artifacts = write_experiment_report_artifacts(result, run_dir)
    result = result_with_artifacts(result, run_dir, report_artifacts)
    prediction_artifact = write_prediction_report(result, run_dir)
    result = result_with_artifacts(result, run_dir, [*report_artifacts, prediction_artifact])
    report_artifacts = write_experiment_report_artifacts(result, run_dir)
    prediction_artifact = write_prediction_report(result, run_dir)
    result = result_with_artifacts(result, run_dir, [*report_artifacts, prediction_artifact])
    write_json(run_dir / "result.json", result.to_json_dict())
    (run_dir / "summary.md").write_text(experiment_summary_markdown(result), encoding="utf-8")
    artifact_dir = run_dir / "artifacts"
    if artifact_dir.exists():
        manifest["artifacts"] = sorted(path.name for path in artifact_dir.iterdir())
    manifest["reports"] = report_artifacts
    manifest["prediction"] = "prediction.json"
    manifest["root_artifacts"] = ["prediction.json", "review.html"]
    write_json(run_dir / "manifest.json", manifest)
    return result


def write_experiment_report_artifacts(result: ExperimentResult, run_dir: Path) -> list[dict[str, Any]]:
    artifact_dir = run_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    artifacts = []
    artifacts.extend(write_ranking_artifacts(result, artifact_dir))
    artifacts.append(
        write_experiment_review_html(
            result,
            run_dir / "review.html",
            relative_links={
                "manifest": "manifest.json",
                "result": "result.json",
                "summary": "summary.md",
                "ranking csv": "artifacts/ranking.csv",
                "ranking svg": "artifacts/ranking.svg",
            },
        )
    )
    return artifacts


def write_prediction_report(result: ExperimentResult, run_dir: Path) -> dict[str, Any]:
    output_path = run_dir / "prediction.json"
    write_json(output_path, prediction_report_from_result(result))
    return {
        "kind": "prediction_report",
        "path": str(output_path),
        "description": "Readiness and risk prediction based on experiment metrics",
    }


def result_with_artifacts(
    result: ExperimentResult,
    run_dir: Path,
    report_artifacts: list[dict[str, Any]],
) -> ExperimentResult:
    artifacts: dict[str, ExperimentArtifact] = {}
    artifact_dir = run_dir / "artifacts"
    if artifact_dir.exists():
        for path in sorted(item for item in artifact_dir.iterdir() if item.is_file()):
            artifacts[str(path)] = ExperimentArtifact(
                kind=artifact_kind(path),
                path=path,
                description=f"Experiment artifact: {path.name}",
            )
    for item in report_artifacts:
        path = Path(str(item["path"]))
        artifacts[str(path)] = ExperimentArtifact(
            kind=str(item["kind"]),
            path=path,
            description=str(item.get("description", "")),
        )
    return replace(result, artifacts=tuple(artifacts.values()))


def artifact_kind(path: Path) -> str:
    name = path.name
    if name.endswith("_observations.json"):
        return "observations"
    if name.endswith("_calibration.json"):
        return "calibration"
    if name.endswith("_render_ground_truth.json"):
        return "render_ground_truth"
    if name.endswith("_phase_manifest.json"):
        return "phase_manifest"
    if name == "ranking.csv":
        return "ranking_csv"
    if name == "ranking.svg":
        return "ranking_svg"
    return path.suffix.lstrip(".") or "artifact"


def run_synthetic_mono_experiment(config: ExperimentConfig, run_dir: Path) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    seed = int(config.dataset.get("seed", 20260611))
    image_size = tuple(config.dataset.get("image_size", (640, 480)))
    method_rows = []
    failures = []
    ground_truth_by_method: dict[str, Any] = {}
    artifact_dir = run_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    for method_id in config.methods:
        method = method_registry.get(method_id)
        if method.topology != "mono":
            failures.append({"method": method_id, "reason": "method is not mono"})
            continue
        target = target_registry.get(method.target_id)
        observations, ground_truth = synthetic_mono_observations(
            observation_id=f"{config.experiment_id}:{method_id}",
            target_type=target.target_type,
            image_size=(int(image_size[0]), int(image_size[1])),
            seed=seed,
        )
        solver = solver_registry.get(method.solver_id)
        calibration = solver.solve(observations)
        write_json(artifact_dir / f"{method_id.replace('.', '_')}_observations.json", observations.to_json_dict())
        write_json(artifact_dir / f"{method_id.replace('.', '_')}_calibration.json", calibration.to_json_dict())
        ground_truth_by_method[method_id] = ground_truth
        method_rows.append(
            {
                "method": method_id,
                "status": str(calibration.status),
                "metrics": calibration.metrics,
            }
        )

    ready_rows = [row for row in method_rows if row["status"] == "ready"]
    rankings = rank_method_rows(ready_rows)
    recommendation = rankings[0]["method"] if rankings else None
    status = ArtifactStatus.READY if ready_rows and not failures else ArtifactStatus.PARTIAL
    result = ExperimentResult(
        experiment_id=config.experiment_id,
        run_id=run_dir.name,
        status=status,
        dataset=config.dataset,
        methods=config.methods,
        metrics={"method_rows": method_rows},
        rankings=tuple(rankings),
        failures=tuple(failures),
        recommendation=recommendation,
        caveats=("synthetic observations bypass image rendering and detector plugins",),
    )
    manifest = {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "run_dir": str(run_dir),
        "dataset": config.dataset,
        "methods": list(config.methods),
        "ground_truth": ground_truth_by_method,
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
    }
    return result, manifest


def run_rendered_passive_mono_experiment(config: ExperimentConfig, run_dir: Path) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    image_size = tuple(config.dataset.get("image_size", (960, 720)))
    view_count = int(config.dataset.get("view_count", 8))
    method_rows = []
    failures = []
    artifact_dir = run_dir / "artifacts"
    rendered_root = artifact_dir / "rendered_views"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    for method_id in config.methods:
        method = method_registry.get(method_id)
        if method.topology != "mono":
            failures.append({"method": method_id, "reason": "method is not mono"})
            continue
        target = target_registry.get(method.target_id)
        if target.target_type not in {"checkerboard", "charuco"}:
            failures.append({"method": method_id, "reason": "rendered passive smoke supports checkerboard and charuco only"})
            continue
        spec = target.default_spec()
        safe_id = method_id.replace(".", "_")
        frame_paths, render_ground_truth = render_camera_model_passive_views(
            spec,
            rendered_root / safe_id,
            view_count=view_count,
            canvas_size=(int(image_size[0]), int(image_size[1])),
        )
        session = CaptureSession(
            session_id=f"{config.experiment_id}:{method_id}",
            topology="mono",
            target=spec,
            camera=CameraSpec(camera_id="cam1", width_px=int(image_size[0]), height_px=int(image_size[1])),
            frames=tuple(
                FrameSet(
                    view_id=f"view{index + 1:03d}",
                    camera_id="cam1",
                    frame_paths=(path,),
                    frame_role="passive",
                )
                for index, path in enumerate(frame_paths)
            ),
            source="synthetic",
        )
        detector = detector_registry.get(method.detector_id)
        observations = detector.detect(session)
        solver = solver_registry.get(method.solver_id)
        calibration = solver.solve(observations)
        write_json(artifact_dir / f"{safe_id}_observations.json", observations.to_json_dict())
        write_json(artifact_dir / f"{safe_id}_calibration.json", calibration.to_json_dict())
        write_json(artifact_dir / f"{safe_id}_render_ground_truth.json", render_ground_truth)
        method_rows.append(
            {
                "method": method_id,
                "status": str(calibration.status),
                "metrics": {
                    **calibration.metrics,
                    **mono_ground_truth_metrics(calibration.camera_matrix, render_ground_truth),
                    "detection_success_rate": detection_success_rate(observations),
                },
            }
        )

    ready_rows = [row for row in method_rows if row["status"] == "ready"]
    rankings = rank_method_rows(ready_rows)
    recommendation = rankings[0]["method"] if rankings else None
    status = ArtifactStatus.READY if ready_rows and not failures else ArtifactStatus.PARTIAL
    result = ExperimentResult(
        experiment_id=config.experiment_id,
        run_id=run_dir.name,
        status=status,
        dataset=config.dataset,
        methods=config.methods,
        metrics={"method_rows": method_rows},
        rankings=tuple(rankings),
        failures=tuple(failures),
        recommendation=recommendation,
        caveats=("rendered views use a pinhole camera plane-projection model without lens distortion",),
    )
    manifest = {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "run_dir": str(run_dir),
        "dataset": config.dataset,
        "methods": list(config.methods),
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
    }
    return result, manifest


def run_rendered_passive_stereo_experiment(config: ExperimentConfig, run_dir: Path) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    image_size = tuple(config.dataset.get("image_size", (960, 720)))
    view_count = int(config.dataset.get("view_count", 8))
    method_rows = []
    failures = []
    artifact_dir = run_dir / "artifacts"
    rendered_root = artifact_dir / "rendered_views"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    for method_id in config.methods:
        method = method_registry.get(method_id)
        if method.topology != "stereo":
            failures.append({"method": method_id, "reason": "method is not stereo"})
            continue
        target = target_registry.get(method.target_id)
        if target.target_type not in {"checkerboard", "charuco"}:
            failures.append({"method": method_id, "reason": "rendered passive stereo smoke supports checkerboard and charuco only"})
            continue
        spec = target.default_spec()
        safe_id = method_id.replace(".", "_")
        left_paths, right_paths, render_ground_truth = render_camera_model_passive_stereo_views(
            spec,
            rendered_root / safe_id,
            view_count=view_count,
            canvas_size=(int(image_size[0]), int(image_size[1])),
        )
        detector = detector_registry.get(method.detector_id)
        left_observations = detector.detect(
            CaptureSession(
                session_id=f"{config.experiment_id}:{method_id}:left",
                topology="mono",
                target=spec,
                camera=CameraSpec(camera_id="left", width_px=int(image_size[0]), height_px=int(image_size[1])),
                frames=frame_sets_for_paths("left", left_paths),
                source="synthetic",
            )
        )
        right_observations = detector.detect(
            CaptureSession(
                session_id=f"{config.experiment_id}:{method_id}:right",
                topology="mono",
                target=spec,
                camera=CameraSpec(camera_id="right", width_px=int(image_size[0]), height_px=int(image_size[1])),
                frames=frame_sets_for_paths("right", right_paths),
                source="synthetic",
            )
        )
        observations = combine_stereo_observations(
            observation_id=f"{config.experiment_id}:{method_id}",
            target_type=target.target_type,
            image_size=(int(image_size[0]), int(image_size[1])),
            left=left_observations,
            right=right_observations,
        )
        solver = solver_registry.get(method.solver_id)
        calibration = solver.solve(observations)
        write_json(artifact_dir / f"{safe_id}_observations.json", observations.to_json_dict())
        write_json(artifact_dir / f"{safe_id}_calibration.json", calibration.to_json_dict())
        write_json(artifact_dir / f"{safe_id}_render_ground_truth.json", render_ground_truth)
        method_rows.append(
            {
                "method": method_id,
                "status": str(calibration.status),
                "metrics": {
                    **calibration.metrics,
                    **stereo_ground_truth_metrics(calibration.metrics, render_ground_truth),
                    "detection_success_rate": detection_success_rate(observations),
                },
            }
        )

    ready_rows = [row for row in method_rows if row["status"] == "ready"]
    rankings = rank_method_rows(ready_rows, primary_metric="rectification_y_p95_px")
    recommendation = rankings[0]["method"] if rankings else None
    status = ArtifactStatus.READY if ready_rows and not failures else ArtifactStatus.PARTIAL
    result = ExperimentResult(
        experiment_id=config.experiment_id,
        run_id=run_dir.name,
        status=status,
        dataset=config.dataset,
        methods=config.methods,
        metrics={"method_rows": method_rows},
        rankings=tuple(rankings),
        failures=tuple(failures),
        recommendation=recommendation,
        caveats=("rendered stereo views use a pinhole camera plane-projection model without lens distortion",),
    )
    manifest = {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "run_dir": str(run_dir),
        "dataset": config.dataset,
        "methods": list(config.methods),
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
    }
    return result, manifest


def run_synthetic_phase_decode_experiment(config: ExperimentConfig, run_dir: Path) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    image_size = tuple(config.dataset.get("image_size", (640, 360)))
    method_rows = []
    failures = []
    artifact_dir = run_dir / "artifacts"
    phase_root = artifact_dir / "phase_assets"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    for method_id in config.methods:
        method = method_registry.get(method_id)
        if method.topology != "mono":
            failures.append({"method": method_id, "reason": "phase decode smoke is mono only"})
            continue
        target = target_registry.get(method.target_id)
        if target.target_type != "phase_screen":
            failures.append({"method": method_id, "reason": "phase decode smoke supports phase_screen targets only"})
            continue
        spec = target.default_spec()
        safe_id = method_id.replace(".", "_")
        asset_dir = phase_root / safe_id
        if config.dataset.get("render_model") == "warped_homography":
            phase_manifest = write_warped_phase_assets(
                spec,
                asset_dir,
                source_size=(int(image_size[0]), int(image_size[1])),
                image_size=(int(image_size[0]), int(image_size[1])),
            )
        else:
            phase_manifest = write_phase_assets(spec, asset_dir, image_size=(int(image_size[0]), int(image_size[1])))
        frame_paths = tuple((asset_dir / frame["path"]).resolve() for frame in phase_manifest["frames"])
        session = CaptureSession(
            session_id=f"{config.experiment_id}:{method_id}",
            topology="mono",
            target=spec,
            camera=CameraSpec(camera_id="cam1", width_px=int(image_size[0]), height_px=int(image_size[1])),
            frames=(
                FrameSet(
                    view_id="view001",
                    camera_id="cam1",
                    frame_paths=frame_paths,
                    frame_role="phase_sequence",
                    metadata={"phase_manifest": str((asset_dir / "manifest.json").resolve())},
                ),
            ),
            source="synthetic",
        )
        detector = detector_registry.get(method.detector_id)
        observations = detector.detect(session)
        metrics = {
            "detection_success_rate": detection_success_rate(observations),
            **phase_decode_metrics(observations),
        }
        write_json(artifact_dir / f"{safe_id}_observations.json", observations.to_json_dict())
        write_json(artifact_dir / f"{safe_id}_phase_manifest.json", phase_manifest)
        method_rows.append(
            {
                "method": method_id,
                "status": "ready" if metrics["detection_success_rate"] > 0.0 else "failed",
                "metrics": metrics,
            }
        )

    ready_rows = [row for row in method_rows if row["status"] == "ready"]
    rankings = rank_method_rows(ready_rows, primary_metric="decode_center_rms_px")
    recommendation = rankings[0]["method"] if rankings else None
    status = ArtifactStatus.READY if ready_rows and not failures else ArtifactStatus.PARTIAL
    result = ExperimentResult(
        experiment_id=config.experiment_id,
        run_id=run_dir.name,
        status=status,
        dataset=config.dataset,
        methods=config.methods,
        metrics={"method_rows": method_rows},
        rankings=tuple(rankings),
        failures=tuple(failures),
        recommendation=recommendation,
        caveats=("phase decode smoke validates target assets and detector output only; it does not solve camera intrinsics",),
    )
    manifest = {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "run_dir": str(run_dir),
        "dataset": config.dataset,
        "methods": list(config.methods),
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
    }
    return result, manifest


def run_synthetic_stereo_experiment(config: ExperimentConfig, run_dir: Path) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    seed = int(config.dataset.get("seed", 20260611))
    image_size = tuple(config.dataset.get("image_size", (640, 480)))
    method_rows = []
    failures = []
    ground_truth_by_method: dict[str, Any] = {}
    artifact_dir = run_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    for method_id in config.methods:
        method = method_registry.get(method_id)
        if method.topology != "stereo":
            failures.append({"method": method_id, "reason": "method is not stereo"})
            continue
        target = target_registry.get(method.target_id)
        observations, ground_truth = synthetic_stereo_observations(
            observation_id=f"{config.experiment_id}:{method_id}",
            target_type=target.target_type,
            image_size=(int(image_size[0]), int(image_size[1])),
            seed=seed,
        )
        solver = solver_registry.get(method.solver_id)
        calibration = solver.solve(observations)
        safe_id = method_id.replace(".", "_")
        write_json(artifact_dir / f"{safe_id}_observations.json", observations.to_json_dict())
        write_json(artifact_dir / f"{safe_id}_calibration.json", calibration.to_json_dict())
        ground_truth_by_method[method_id] = ground_truth
        method_rows.append(
            {
                "method": method_id,
                "status": str(calibration.status),
                "metrics": calibration.metrics,
            }
        )

    ready_rows = [row for row in method_rows if row["status"] == "ready"]
    rankings = rank_method_rows(ready_rows, primary_metric="rectification_y_p95_px")
    recommendation = rankings[0]["method"] if rankings else None
    status = ArtifactStatus.READY if ready_rows and not failures else ArtifactStatus.PARTIAL
    result = ExperimentResult(
        experiment_id=config.experiment_id,
        run_id=run_dir.name,
        status=status,
        dataset=config.dataset,
        methods=config.methods,
        metrics={"method_rows": method_rows},
        rankings=tuple(rankings),
        failures=tuple(failures),
        recommendation=recommendation,
        caveats=("synthetic observations bypass image rendering and detector plugins",),
    )
    manifest = {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "run_dir": str(run_dir),
        "dataset": config.dataset,
        "methods": list(config.methods),
        "ground_truth": ground_truth_by_method,
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
    }
    return result, manifest


def rank_method_rows(rows: list[dict[str, Any]], primary_metric: str = "validation_rms_px") -> list[dict[str, Any]]:
    ranked = sorted(
        rows,
        key=lambda row: float(row.get("metrics", {}).get(primary_metric) or float("inf")),
    )
    return [
        {
            "rank": index + 1,
            "method": str(row["method"]),
            "score": float(row.get("metrics", {}).get(primary_metric) or float("inf")),
            "primary_metric": primary_metric,
        }
        for index, row in enumerate(ranked)
    ]


def detection_success_rate(observations: Any) -> float:
    if not observations.views:
        return 0.0
    accepted = sum(1 for view in observations.views if view.accepted)
    return accepted / len(observations.views)


def phase_decode_metrics(observations: ObservationSet) -> dict[str, float]:
    errors = []
    for view in observations.accepted_views():
        if "mean_decode_error_px" in view.quality:
            errors.append(float(view.quality["mean_decode_error_px"]))
    if not errors:
        return {"decode_center_rms_px": float("inf"), "decode_p95_px": float("inf")}
    return {
        "decode_center_rms_px": float(sum(value * value for value in errors) / len(errors)) ** 0.5,
        "decode_p95_px": float(max(view.quality.get("max_decode_error_px", 0.0) for view in observations.accepted_views())),
    }


def mono_ground_truth_metrics(camera_matrix: Any, render_ground_truth: dict[str, Any]) -> dict[str, float]:
    if camera_matrix is None:
        return {}
    estimated = matrix3x3(camera_matrix)
    truth = matrix3x3(render_ground_truth["camera_matrix"])
    return {
        "gt_fx_error_px": abs(float(estimated[0, 0] - truth[0, 0])),
        "gt_fy_error_px": abs(float(estimated[1, 1] - truth[1, 1])),
        "gt_principal_point_error_px": float(np.linalg.norm(estimated[:2, 2] - truth[:2, 2])),
        "gt_focal_relative_error": float(
            np.mean(
                [
                    abs(float(estimated[0, 0] - truth[0, 0])) / max(abs(float(truth[0, 0])), 1e-9),
                    abs(float(estimated[1, 1] - truth[1, 1])) / max(abs(float(truth[1, 1])), 1e-9),
                ]
            )
        ),
    }


def stereo_ground_truth_metrics(calibration_metrics: dict[str, Any], render_ground_truth: dict[str, Any]) -> dict[str, float]:
    baseline = calibration_metrics.get("baseline_m")
    truth_baseline = render_ground_truth.get("baseline_m")
    if baseline is None or truth_baseline is None:
        return {}
    baseline_f = float(baseline)
    truth_f = float(truth_baseline)
    return {
        "gt_baseline_m": truth_f,
        "gt_baseline_error_m": abs(baseline_f - truth_f),
        "gt_baseline_relative_error": abs(baseline_f - truth_f) / max(abs(truth_f), 1e-12),
    }


def matrix3x3(value: Any) -> np.ndarray:
    return np.asarray(value, dtype=np.float64).reshape(3, 3)


def frame_sets_for_paths(camera_id: str, paths: list[Path]) -> tuple[FrameSet, ...]:
    return tuple(
        FrameSet(
            view_id=f"view{index + 1:03d}",
            camera_id=camera_id,
            frame_paths=(path,),
            frame_role="passive",
        )
        for index, path in enumerate(paths)
    )


def combine_stereo_observations(
    observation_id: str,
    target_type: str,
    image_size: tuple[int, int],
    left: ObservationSet,
    right: ObservationSet,
) -> ObservationSet:
    views: list[ObservationView] = []
    views.extend(left.views)
    views.extend(right.views)
    return ObservationSet(
        observation_id=observation_id,
        target_type=target_type,
        topology="stereo",
        image_size=image_size,
        views=tuple(views),
        metadata={
            "left_observation_id": left.observation_id,
            "right_observation_id": right.observation_id,
        },
    )
