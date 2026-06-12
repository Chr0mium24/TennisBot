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
from camera_calib_lab.simulation.render_phase import render_camera_model_phase_session, write_warped_phase_assets
from camera_calib_lab.simulation.prediction import prediction_report_from_result
from camera_calib_lab.simulation.synthetic_session import synthetic_mono_observations, synthetic_stereo_observations
from camera_calib_lab.detection.phase.photometric import (
    CandidateImagingModel,
    FringePatchConfig,
    encode_candidate_frames,
    estimate_fringe_xy_center,
    estimate_photometric_candidate_center,
    render_fringe_xy_patch,
)
from camera_calib_lab.routes.phase_reprojection import (
    PhaseFullBoardPhotometricConfig,
    PhaseRouteP1Config,
    PhaseRouteScorecardConfig,
    PhaseReprojectionRouteConfig,
    PhaseReprojectionSweepConfig,
    phase_route_handoff_markdown,
    run_phase_route_p1_scorecard,
    run_phase_route_scorecard,
    run_phase_fullboard_photometric_route,
    run_phase_reprojection_route,
    run_phase_reprojection_sweep,
)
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
    elif config.dataset.get("source") == "synthetic_rendered_phase" and config.dataset.get("topology") == "mono":
        result, manifest = run_synthetic_rendered_phase_experiment(config, run_dir)
    elif config.dataset.get("source") == "synthetic_phase_photometric" and config.dataset.get("topology") == "mono":
        result, manifest = run_synthetic_phase_photometric_experiment(config, run_dir)
    elif config.dataset.get("source") == "synthetic_phase_reprojection_route" and config.dataset.get("topology") == "mono":
        result, manifest = run_synthetic_phase_reprojection_route_experiment(config, run_dir)
    elif config.dataset.get("source") == "synthetic_phase_reprojection_sweep" and config.dataset.get("topology") == "mono":
        result, manifest = run_synthetic_phase_reprojection_sweep_experiment(config, run_dir)
    elif config.dataset.get("source") == "synthetic_phase_fullboard_photometric" and config.dataset.get("topology") == "mono":
        result, manifest = run_synthetic_phase_fullboard_photometric_experiment(config, run_dir)
    elif config.dataset.get("source") == "synthetic_phase_route_scorecard" and config.dataset.get("topology") == "mono":
        result, manifest = run_synthetic_phase_route_scorecard_experiment(config, run_dir)
    elif config.dataset.get("source") == "synthetic_phase_route_p1_scorecard" and config.dataset.get("topology") == "mono":
        result, manifest = run_synthetic_phase_route_p1_scorecard_experiment(config, run_dir)
    else:
        result = dry_run_experiment(config, run_id=run_dir.name)
        manifest = {
            "status": "blocked",
            "reason": (
                "supported sources: synthetic mono/stereo, synthetic_rendered mono/stereo, "
                "synthetic_phase mono, synthetic_rendered_phase mono, synthetic_phase_photometric mono, "
                "synthetic_phase_reprojection_route mono, synthetic_phase_reprojection_sweep mono, "
                "synthetic_phase_fullboard_photometric mono, synthetic_phase_route_scorecard mono, "
                "synthetic_phase_route_p1_scorecard mono"
            ),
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
    if name.endswith("_phase_observation.json"):
        return "phase_observation"
    if name.endswith("_phase_route_result.json"):
        return "phase_route_result"
    if name == "phase_reprojection_validation_sweep.json":
        return "phase_route_sweep"
    if name == "phase_route_multiview_results.json":
        return "phase_route_multiview_results"
    if name == "phase_route_fullboard_results.json":
        return "phase_route_fullboard_results"
    if name.endswith("_phase_fullboard_photometric_result.json"):
        return "phase_fullboard_photometric_result"
    if name == "phase_route_scorecard.json":
        return "phase_route_scorecard"
    if name == "phase_route_readiness.json":
        return "phase_route_readiness"
    if name == "phase_route_handoff.json":
        return "phase_route_handoff"
    if name == "phase_route_handoff.md":
        return "phase_route_handoff_markdown"
    if name == "phase_route_p1_scorecard.json":
        return "phase_route_p1_scorecard"
    if name.startswith("phase_route_p1_"):
        return "phase_route_p1_artifact"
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


def run_synthetic_rendered_phase_experiment(config: ExperimentConfig, run_dir: Path) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    image_size = tuple(config.dataset.get("image_size", (960, 540)))
    source_size = tuple(config.dataset.get("source_size", (640, 360)))
    view_count = int(config.dataset.get("view_count", 6))
    screen_width_m = float(config.dataset.get("screen_width_m", 0.42))
    noise_sigma = float(config.dataset.get("noise_sigma", 0.0))
    seed = int(config.dataset.get("seed", 20260612))
    manifest_geometry_mode = str(config.dataset.get("manifest_geometry_mode", "exact"))
    temporal_blend = float(config.dataset.get("temporal_blend", 0.0))
    frame_shift = tuple(config.dataset.get("frame_shift_per_index_px", (0.0, 0.0)))
    moire_contrast = float(config.dataset.get("moire_contrast", 0.0))
    moire_period = tuple(config.dataset.get("moire_period_px", (18.0, 18.0)))
    vertical_band_contrast = float(config.dataset.get("vertical_band_contrast", 0.0))
    vertical_band_period = float(config.dataset.get("vertical_band_period_px", 96.0))
    stale_frame_interval = int(config.dataset.get("stale_frame_interval", 0))
    imaging_payload = config.dataset.get("imaging")
    imaging = None if imaging_payload is None else candidate_model_from_mapping(imaging_payload)
    method_rows = []
    failures = []
    artifact_dir = run_dir / "artifacts"
    rendered_root = artifact_dir / "rendered_phase_sessions"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    for method_id in config.methods:
        method = method_registry.get(method_id)
        if method.topology != "mono":
            failures.append({"method": method_id, "reason": "rendered phase smoke is mono only"})
            continue
        target = target_registry.get(method.target_id)
        if target.target_type != "phase_screen":
            failures.append({"method": method_id, "reason": "rendered phase smoke supports phase_screen targets only"})
            continue
        spec = target.default_spec()
        safe_id = method_id.replace(".", "_")
        render = render_camera_model_phase_session(
            spec,
            rendered_root / safe_id,
            view_count=view_count,
            source_size=(int(source_size[0]), int(source_size[1])),
            image_size=(int(image_size[0]), int(image_size[1])),
            screen_width_m=screen_width_m,
            imaging=imaging,
            noise_sigma=noise_sigma,
            seed=seed,
            manifest_geometry_mode=manifest_geometry_mode,
            temporal_blend=temporal_blend,
            frame_shift_per_index_px=(float(frame_shift[0]), float(frame_shift[1])),
            moire_contrast=moire_contrast,
            moire_period_px=(float(moire_period[0]), float(moire_period[1])),
            vertical_band_contrast=vertical_band_contrast,
            vertical_band_period_px=vertical_band_period,
            stale_frame_interval=stale_frame_interval,
        )
        session = render["session"]
        detector = detector_registry.get(method.detector_id)
        observations = detector.detect(session)
        solver = solver_registry.get(method.solver_id)
        calibration = solver.solve(observations)
        render_ground_truth = render["ground_truth"]
        write_json(artifact_dir / f"{safe_id}_observations.json", observations.to_json_dict())
        write_json(artifact_dir / f"{safe_id}_calibration.json", calibration.to_json_dict())
        write_json(artifact_dir / f"{safe_id}_render_ground_truth.json", render_ground_truth)
        write_json(artifact_dir / f"{safe_id}_capture_manifest.json", render["capture_manifest"])
        method_rows.append(
            {
                "method": method_id,
                "status": str(calibration.status),
                "metrics": {
                    **calibration.metrics,
                    **mono_ground_truth_metrics(calibration.camera_matrix, render_ground_truth),
                    "detection_success_rate": detection_success_rate(observations),
                    **phase_decode_metrics(observations),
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
        caveats=(
            "rendered phase frames use a pinhole camera/display plane model plus optional PSF/ISP degradation; "
            "the detector and mono solver are the same route used by real phase captures",
        ),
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


def run_synthetic_phase_photometric_experiment(
    config: ExperimentConfig,
    run_dir: Path,
) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    seed = int(config.dataset.get("seed", 20260611))
    sample_count = int(config.dataset.get("sample_count", 8))
    patch_config = FringePatchConfig(
        patch_size_px=int(config.dataset.get("patch_size_px", 72)),
        pitch_px=float(config.dataset.get("pitch_px", 18.0)),
        phase_steps=int(config.dataset.get("phase_steps", 4)),
    )
    center_jitter_px = float(config.dataset.get("center_jitter_px", 8.0))
    initial_noise_px = float(config.dataset.get("initial_noise_px", 0.6))
    observed_model = candidate_model_from_mapping(
        {
            "name": "elliptic:3.5",
            "defocus_radius_px": 3.5,
            "defocus_ellipticity": 0.62,
            "defocus_angle_deg": 28.0,
            "gamma": 2.2,
            "exposure": 0.9,
            **dict(config.dataset.get("observed_imaging", {})),
        }
    )
    candidates = [
        candidate_model_from_mapping(item)
        for item in config.dataset.get(
            "fit_imaging_candidates",
            (
                {"name": "simple:0"},
                {
                    "name": observed_model.name,
                    "defocus_radius_px": observed_model.defocus_radius_px,
                    "defocus_ellipticity": observed_model.defocus_ellipticity,
                    "defocus_angle_deg": observed_model.defocus_angle_deg,
                    "gamma": observed_model.gamma,
                    "exposure": observed_model.exposure,
                    "black_level": observed_model.black_level,
                },
            ),
        )
    ]
    artifact_dir = run_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    method_rows = []
    failures = []

    for method_id in config.methods:
        method = method_registry.get(method_id)
        if method.topology != "mono":
            failures.append({"method": method_id, "reason": "phase photometric precision is mono only"})
            continue
        if method.target_id != "phase.screen":
            failures.append({"method": method_id, "reason": "phase photometric precision supports phase.screen only"})
            continue
        method_rng = np.random.default_rng(seed)
        samples = phase_photometric_samples(
            method_id=method_id,
            rng=method_rng,
            sample_count=sample_count,
            patch_config=patch_config,
            observed_model=observed_model,
            candidates=candidates,
            center_jitter_px=center_jitter_px,
            initial_noise_px=initial_noise_px,
        )
        metrics = phase_photometric_metrics(samples)
        safe_id = method_id.replace(".", "_")
        write_json(artifact_dir / f"{safe_id}_samples.json", {"method": method_id, "samples": samples})
        write_json(artifact_dir / f"{safe_id}_metrics.json", metrics)
        method_rows.append(
            {
                "method": method_id,
                "status": "ready" if metrics["detection_success_rate"] > 0.0 else "failed",
                "metrics": metrics,
            }
        )

    ready_rows = [row for row in method_rows if row["status"] == "ready"]
    rankings = rank_method_rows(ready_rows, primary_metric="roi_center_rms_px")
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
        caveats=(
            "synthetic phase photometric precision uses local ROI frames with PSF/ISP degradation; "
            "it validates defocus-aware point refinement before full camera calibration",
        ),
    )
    manifest = {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "run_dir": str(run_dir),
        "dataset": config.dataset,
        "methods": list(config.methods),
        "patch_config": {
            "patch_size_px": patch_config.patch_size_px,
            "pitch_px": patch_config.pitch_px,
            "phase_steps": patch_config.phase_steps,
        },
        "observed_imaging": observed_model.__dict__,
        "fit_imaging_candidates": [candidate.__dict__ for candidate in candidates],
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
    }
    return result, manifest


def candidate_model_from_mapping(payload: Any) -> CandidateImagingModel:
    if isinstance(payload, str):
        return CandidateImagingModel(name=payload)
    if not isinstance(payload, dict):
        raise ValueError("phase photometric candidate model must be a mapping or string")
    return CandidateImagingModel(
        name=str(payload.get("name", "candidate")),
        defocus_radius_px=float(payload.get("defocus_radius_px", 0.0)),
        defocus_ellipticity=float(payload.get("defocus_ellipticity", 1.0)),
        defocus_angle_deg=float(payload.get("defocus_angle_deg", 0.0)),
        motion_blur_px=float(payload.get("motion_blur_px", 0.0)),
        motion_angle_deg=float(payload.get("motion_angle_deg", 0.0)),
        gamma=float(payload.get("gamma", 1.0)),
        exposure=float(payload.get("exposure", 1.0)),
        black_level=float(payload.get("black_level", 0.0)),
    )


def phase_photometric_samples(
    method_id: str,
    rng: np.random.Generator,
    sample_count: int,
    patch_config: FringePatchConfig,
    observed_model: CandidateImagingModel,
    candidates: list[CandidateImagingModel],
    center_jitter_px: float,
    initial_noise_px: float,
) -> list[dict[str, Any]]:
    samples = []
    nominal_center = np.asarray([0.5 * patch_config.patch_size_px, 0.5 * patch_config.patch_size_px], dtype=np.float64)
    for index in range(sample_count):
        truth = nominal_center + rng.uniform(-center_jitter_px, center_jitter_px, size=2)
        initial = truth + rng.normal(0.0, initial_noise_px, size=2)
        frames = encode_candidate_frames(render_fringe_xy_patch(truth, patch_config), observed_model)
        if method_id == "phase.mono.photometric_candidate_reprojection":
            estimate = estimate_photometric_candidate_center(frames, initial, patch_config, candidates)
            center = None if estimate is None else np.asarray(estimate.center, dtype=np.float64)
            candidate_name = None if estimate is None else estimate.candidate_name
            residual_rms = None if estimate is None else estimate.residual_rms
            direct_seed = None if estimate is None else estimate.direct_seed
        else:
            decoded = estimate_fringe_xy_center(frames, initial, patch_config.pitch_px, patch_config.phase_steps)
            center = decoded
            candidate_name = None
            residual_rms = None
            direct_seed = None
        error = None if center is None else float(np.linalg.norm(center - truth))
        samples.append(
            {
                "sample_id": f"sample{index + 1:03d}",
                "truth_center_px": [float(truth[0]), float(truth[1])],
                "initial_center_px": [float(initial[0]), float(initial[1])],
                "estimated_center_px": None if center is None else [float(center[0]), float(center[1])],
                "center_error_px": error,
                "selected_candidate": candidate_name,
                "photometric_residual_rms": residual_rms,
                "direct_seed_px": direct_seed,
            }
        )
    return samples


def phase_photometric_metrics(samples: list[dict[str, Any]]) -> dict[str, Any]:
    errors = [float(sample["center_error_px"]) for sample in samples if sample.get("center_error_px") is not None]
    residuals = [
        float(sample["photometric_residual_rms"])
        for sample in samples
        if sample.get("photometric_residual_rms") is not None
    ]
    selected_counts: dict[str, int] = {}
    for sample in samples:
        selected = sample.get("selected_candidate")
        if selected is not None:
            selected_counts[str(selected)] = selected_counts.get(str(selected), 0) + 1
    return {
        "detection_success_rate": len(errors) / max(1, len(samples)),
        "sample_count": len(samples),
        "accepted_samples": len(errors),
        "roi_center_rms_px": rms_float(errors),
        "roi_center_p95_px": percentile_float(errors, 95),
        "roi_center_max_px": max(errors) if errors else None,
        "photometric_residual_rms": rms_float(residuals),
        "selected_candidate_counts": selected_counts,
    }


def run_synthetic_phase_reprojection_route_experiment(
    config: ExperimentConfig,
    run_dir: Path,
) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    route_config = phase_route_config_from_dataset(config.experiment_id, config.dataset)
    artifact_dir = run_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    method_rows = []
    failures = []

    for method_id in config.methods:
        method = method_registry.get(method_id)
        if method.topology != "mono":
            failures.append({"method": method_id, "reason": "phase reprojection route is mono only"})
            continue
        if method.target_id != "phase.screen":
            failures.append({"method": method_id, "reason": "phase reprojection route supports phase.screen only"})
            continue
        run = run_phase_reprojection_route(route_config, method_id)
        safe_id = method_id.replace(".", "_")
        write_json(artifact_dir / f"{safe_id}_phase_observation.json", run.phase_observation.to_json_dict())
        write_json(artifact_dir / f"{safe_id}_observations.json", run.observations.to_json_dict())
        write_json(artifact_dir / f"{safe_id}_calibration.json", run.calibration.to_json_dict())
        write_json(artifact_dir / f"{safe_id}_phase_route_result.json", run.route_result.to_json_dict())
        method_rows.append(
            {
                "method": method_id,
                "status": str(run.route_result.status),
                "accepted": run.route_result.accepted,
                "metrics": run.route_result.metrics,
                "validation": run.route_result.validation,
            }
        )

    ready_rows = [row for row in method_rows if row["status"] == "ready"]
    rankings = rank_method_rows(ready_rows, primary_metric=str(config.metrics.get("primary", "held_out_validation_rms_px")))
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
        caveats=(
            "synthetic phase reprojection route validates the route artifact shape and multiview calibration loop; "
            "it is not yet the full legacy full-board photometric route",
        ),
    )
    manifest = {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "run_dir": str(run_dir),
        "dataset": config.dataset,
        "methods": list(config.methods),
        "route": "phase_reprojection",
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
    }
    return result, manifest


def run_synthetic_phase_reprojection_sweep_experiment(
    config: ExperimentConfig,
    run_dir: Path,
) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    artifact_dir = run_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    route_config = phase_route_config_from_dataset(config.experiment_id, config.dataset)
    sweep_config = PhaseReprojectionSweepConfig(
        route_id=config.experiment_id,
        seed=int(config.dataset.get("seed", 20260612)),
        repeats=int(config.dataset.get("repeats", 2)),
        seed_step=int(config.dataset.get("seed_step", 1009)),
        scenarios=tuple(str(item) for item in config.dataset.get("scenarios", ("elliptic_defocus", "mismatched_defocus"))),
        route_config=route_config,
        max_validation_rms_ratio=float(config.dataset.get("max_validation_rms_ratio", 0.95)),
        max_calibration_rms_ratio=float(config.dataset.get("max_calibration_rms_ratio", 0.95)),
    )
    sweep = run_phase_reprojection_sweep(sweep_config, config.methods)
    write_json(artifact_dir / "phase_reprojection_validation_sweep.json", sweep)
    method_rows = []
    for method_id, metrics in sweep["summary"].items():
        method_rows.append(
            {
                "method": method_id,
                "status": "ready" if metrics.get("accepted_runs", 0) > 0 else "partial",
                "accepted": metrics.get("accepted_runs", 0) == metrics.get("runs", 0),
                "metrics": metrics,
            }
        )
    ready_rows = [row for row in method_rows if row["status"] == "ready"]
    rankings = rank_method_rows(ready_rows, primary_metric=str(config.metrics.get("primary", "validation_rms_px")))
    recommendation = rankings[0]["method"] if rankings else None
    result = ExperimentResult(
        experiment_id=config.experiment_id,
        run_id=run_dir.name,
        status=ArtifactStatus.READY if sweep["accepted"] else ArtifactStatus.PARTIAL,
        dataset=config.dataset,
        methods=config.methods,
        metrics={
            "method_rows": method_rows,
            "acceptance": sweep["acceptance"],
        },
        rankings=tuple(rankings),
        failures=tuple(check for check in sweep["acceptance"]["checks"] if not check["accepted"]),
        recommendation=recommendation,
        caveats=(
            "synthetic phase reprojection sweep is the first route-level acceptance artifact; "
            "full-board photometric optimization is still a later route stage",
        ),
    )
    manifest = {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "run_dir": str(run_dir),
        "dataset": config.dataset,
        "methods": list(config.methods),
        "route": "phase_reprojection",
        "sweep": "phase_reprojection_validation_sweep.json",
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
    }
    return result, manifest


def phase_route_config_from_dataset(route_id: str, dataset: dict[str, Any]) -> PhaseReprojectionRouteConfig:
    observed = candidate_model_from_mapping(
        {
            "name": "elliptic:3.5",
            "defocus_radius_px": 3.5,
            "defocus_ellipticity": 0.62,
            "defocus_angle_deg": 28.0,
            "gamma": 2.2,
            "exposure": 0.9,
            **dict(dataset.get("observed_imaging", {})),
        }
    )
    candidates = tuple(
        candidate_model_from_mapping(item)
        for item in dataset.get(
            "fit_imaging_candidates",
            (
                {"name": "simple:0"},
                observed.__dict__,
            ),
        )
    )
    image_size = tuple(dataset.get("image_size", (960, 540)))
    return PhaseReprojectionRouteConfig(
        route_id=route_id,
        seed=int(dataset.get("seed", 20260612)),
        image_size=(int(image_size[0]), int(image_size[1])),
        cols=int(dataset.get("cols", 6)),
        rows=int(dataset.get("rows", 4)),
        spacing_m=float(dataset.get("spacing_m", 0.052)),
        view_count=int(dataset.get("view_count", 6)),
        validation_views=int(dataset.get("validation_views", 1)),
        cross_validation_folds=int(dataset.get("cross_validation_folds", 0)),
        coarse_noise_px=float(dataset.get("coarse_noise_px", 0.08)),
        initial_noise_px=float(dataset.get("initial_noise_px", 0.6)),
        patch_size_px=int(dataset.get("patch_size_px", 72)),
        pitch_px=float(dataset.get("pitch_px", 18.0)),
        phase_steps=int(dataset.get("phase_steps", 4)),
        center_jitter_px=float(dataset.get("center_jitter_px", 8.0)),
        observed_imaging=observed,
        fit_imaging_candidates=candidates,
    )


def run_synthetic_phase_fullboard_photometric_experiment(
    config: ExperimentConfig,
    run_dir: Path,
) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    fullboard_config = phase_fullboard_config_from_dataset(config.experiment_id, config.dataset)
    artifact_dir = run_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    method_rows = []
    failures = []

    for method_id in config.methods:
        method = method_registry.get(method_id)
        if method.topology != "mono":
            failures.append({"method": method_id, "reason": "phase fullboard photometric route is mono only"})
            continue
        if method.target_id != "phase.screen":
            failures.append({"method": method_id, "reason": "phase fullboard photometric route supports phase.screen only"})
            continue
        result = run_phase_fullboard_photometric_route(fullboard_config, method_id)
        safe_id = method_id.replace(".", "_")
        write_json(artifact_dir / f"{safe_id}_phase_fullboard_photometric_result.json", result.to_json_dict())
        method_rows.append(
            {
                "method": method_id,
                "status": str(result.status),
                "accepted": result.accepted,
                "metrics": result.metrics,
                "selected_candidate": result.selected_candidate,
                "gates": result.gates,
            }
        )

    ready_rows = [row for row in method_rows if row["status"] == "ready"]
    rankings = rank_method_rows(ready_rows, primary_metric=str(config.metrics.get("primary", "grid_validation_image_rms_px")))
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
        caveats=(
            "synthetic fullboard photometric route optimizes a homography over a full-board intensity residual; "
            "it is not yet full camera-intrinsic bundle adjustment",
        ),
    )
    manifest = {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "run_dir": str(run_dir),
        "dataset": config.dataset,
        "methods": list(config.methods),
        "route": "phase_reprojection.fullboard_photometric",
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
    }
    return result, manifest


def phase_fullboard_config_from_dataset(route_id: str, dataset: dict[str, Any]) -> PhaseFullBoardPhotometricConfig:
    observed = candidate_model_from_mapping(
        {
            "name": "elliptic:3.5",
            "defocus_radius_px": 3.5,
            "defocus_ellipticity": 0.62,
            "defocus_angle_deg": 28.0,
            "gamma": 2.2,
            "exposure": 0.9,
            **dict(dataset.get("observed_imaging", {})),
        }
    )
    candidates = tuple(
        candidate_model_from_mapping(item)
        for item in dataset.get(
            "fit_imaging_candidates",
            (
                {"name": "simple:0"},
                observed.__dict__,
            ),
        )
    )
    image_size = tuple(dataset.get("image_size", (640, 360)))
    board_size = tuple(dataset.get("board_size_px", (360, 240)))
    steps = tuple(float(value) for value in dataset.get("optimization_steps_px", (3.0, 1.0, 0.35, 0.12)))
    return PhaseFullBoardPhotometricConfig(
        route_id=route_id,
        seed=int(dataset.get("seed", 20260612)),
        image_size=(int(image_size[0]), int(image_size[1])),
        board_size_px=(int(board_size[0]), int(board_size[1])),
        cols=int(dataset.get("cols", 6)),
        rows=int(dataset.get("rows", 4)),
        margin_px=float(dataset.get("margin_px", 36.0)),
        pitch_px=float(dataset.get("pitch_px", 18.0)),
        coarse_corner_noise_px=float(dataset.get("coarse_corner_noise_px", 4.0)),
        residual_stride=int(dataset.get("residual_stride", 3)),
        optimization_steps_px=steps,
        observed_imaging=observed,
        fit_imaging_candidates=candidates,
        max_grid_validation_image_rms_px=float(dataset.get("max_grid_validation_image_rms_px", 0.50)),
    )


def run_synthetic_phase_route_scorecard_experiment(
    config: ExperimentConfig,
    run_dir: Path,
) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    artifact_dir = run_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    scorecard_config = phase_route_scorecard_config_from_dataset(config.experiment_id, config.dataset)
    scorecard_run = run_phase_route_scorecard(scorecard_config, config.methods)

    write_json(artifact_dir / "phase_route_multiview_results.json", scorecard_run.stage_outputs["multiview"])
    write_json(artifact_dir / "phase_reprojection_validation_sweep.json", scorecard_run.stage_outputs["sweep"])
    write_json(artifact_dir / "phase_route_fullboard_results.json", scorecard_run.stage_outputs["fullboard"])
    write_json(artifact_dir / "phase_route_scorecard.json", scorecard_run.scorecard.to_json_dict())
    write_json(artifact_dir / "phase_route_readiness.json", scorecard_run.readiness.to_json_dict())
    write_json(artifact_dir / "phase_route_handoff.json", scorecard_run.handoff.to_json_dict())
    (artifact_dir / "phase_route_handoff.md").write_text(
        phase_route_handoff_markdown(scorecard_run.scorecard, scorecard_run.readiness, scorecard_run.handoff),
        encoding="utf-8",
    )

    row = {
        "method": scorecard_run.scorecard.recommended_method or config.methods[-1],
        "status": str(scorecard_run.scorecard.status),
        "accepted": scorecard_run.scorecard.accepted,
        "metrics": scorecard_run.scorecard.metrics,
        "gates": scorecard_run.scorecard.gates,
    }
    result = ExperimentResult(
        experiment_id=config.experiment_id,
        run_id=run_dir.name,
        status=ArtifactStatus.READY if scorecard_run.handoff.accepted else ArtifactStatus.PARTIAL,
        dataset=config.dataset,
        methods=config.methods,
        metrics={
            "method_rows": [row],
            "scorecard": scorecard_run.scorecard.to_json_dict(),
            "readiness": scorecard_run.readiness.to_json_dict(),
            "handoff": scorecard_run.handoff.to_json_dict(),
        },
        rankings=tuple(rank_method_rows([row], primary_metric=str(config.metrics.get("primary", "route_readiness_score")))),
        failures=scorecard_run.readiness.blockers,
        recommendation=scorecard_run.scorecard.recommended_method,
        caveats=(
            "phase route scorecard aggregates P0 synthetic route artifacts; real captured phase mono/stereo remains a later evidence layer",
        ),
    )
    manifest = {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "run_dir": str(run_dir),
        "dataset": config.dataset,
        "methods": list(config.methods),
        "route": "phase_reprojection.scorecard",
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
    }
    return result, manifest


def phase_route_scorecard_config_from_dataset(route_id: str, dataset: dict[str, Any]) -> PhaseRouteScorecardConfig:
    route_config = phase_route_config_from_dataset(route_id, dataset)
    fullboard_config = phase_fullboard_config_from_dataset(route_id, dataset)
    sweep_config = PhaseReprojectionSweepConfig(
        route_id=route_id,
        seed=int(dataset.get("seed", 20260612)),
        repeats=int(dataset.get("repeats", 2)),
        seed_step=int(dataset.get("seed_step", 1009)),
        scenarios=tuple(str(item) for item in dataset.get("scenarios", ("elliptic_defocus", "mismatched_defocus"))),
        route_config=route_config,
        max_validation_rms_ratio=float(dataset.get("max_validation_rms_ratio", 0.95)),
        max_calibration_rms_ratio=float(dataset.get("max_calibration_rms_ratio", 0.95)),
    )
    return PhaseRouteScorecardConfig(
        route_id=route_id,
        route_config=route_config,
        sweep_config=sweep_config,
        fullboard_config=fullboard_config,
        max_multiview_validation_rms_px=float(dataset.get("max_multiview_validation_rms_px", 0.002)),
        max_sweep_validation_rms_px=float(dataset.get("max_sweep_validation_rms_px", 0.002)),
        max_fullboard_grid_rms_px=float(dataset.get("max_fullboard_grid_rms_px", 0.5)),
        min_sweep_improvement_ratio=float(dataset.get("min_sweep_improvement_ratio", 0.95)),
    )


def run_synthetic_phase_route_p1_scorecard_experiment(
    config: ExperimentConfig,
    run_dir: Path,
) -> tuple[ExperimentResult, dict[str, Any]]:
    load_builtin_plugins()
    artifact_dir = run_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    p1_config = phase_route_p1_config_from_dataset(config.experiment_id, config.dataset)
    p1 = run_phase_route_p1_scorecard(p1_config, config.methods)

    write_json(artifact_dir / "phase_route_p1_scorecard.json", p1)
    write_json(artifact_dir / "phase_route_p1_degradation_gates.json", p1["degradation"])
    write_json(artifact_dir / "phase_route_p1_corner_report.json", p1["corner_report"])
    write_json(artifact_dir / "phase_route_p1_real_phase_adapter.json", p1["real_phase_adapter"])
    write_json(artifact_dir / "phase_route_p1_passive_sensitivity.json", p1["passive_sensitivity"])
    write_json(artifact_dir / "phase_route_p1_rms_summary.json", p1["rms_summary"])

    accepted_gates = sum(1 for gate in p1["gates"] if gate["accepted"])
    p1_readiness_score = accepted_gates / max(1, len(p1["gates"]))
    row = {
        "method": p1["recommended_method"] or config.methods[-1],
        "status": p1["status"],
        "accepted": p1["accepted"],
        "metrics": {
            "p1_readiness_score": p1_readiness_score,
            "best_phase_validation_rms_px": p1["rms_summary"].get("best_phase_validation_rms_px"),
        },
        "gates": p1["gates"],
    }
    result = ExperimentResult(
        experiment_id=config.experiment_id,
        run_id=run_dir.name,
        status=ArtifactStatus.READY if p1["accepted"] else ArtifactStatus.PARTIAL,
        dataset=config.dataset,
        methods=config.methods,
        metrics={"method_rows": [row], "p1_scorecard": p1},
        rankings=tuple(rank_method_rows([row], primary_metric=str(config.metrics.get("primary", "p1_readiness_score")))),
        failures=tuple(gate for gate in p1["gates"] if not gate["accepted"]),
        recommendation=p1["recommended_method"],
        caveats=(
            "P1 scorecard covers synthetic degradation gates, route-compatible real adapter, "
            "corner report, passive sensitivity, and RMS aggregation; physical hardware evidence still requires a real capture run",
        ),
    )
    manifest = {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "run_dir": str(run_dir),
        "dataset": config.dataset,
        "methods": list(config.methods),
        "route": "phase_reprojection.p1_scorecard",
        "artifacts": sorted(path.name for path in artifact_dir.iterdir()),
    }
    return result, manifest


def phase_route_p1_config_from_dataset(route_id: str, dataset: dict[str, Any]) -> PhaseRouteP1Config:
    route_config = phase_route_config_from_dataset(route_id, dataset)
    fullboard_config = phase_fullboard_config_from_dataset(route_id, dataset)
    p0_config = phase_route_scorecard_config_from_dataset(route_id, dataset)
    return PhaseRouteP1Config(
        route_id=route_id,
        route_config=route_config,
        fullboard_config=fullboard_config,
        p0_scorecard_config=p0_config,
        degradation_scenarios=tuple(
            str(item)
            for item in dataset.get(
                "degradation_scenarios",
                ("motion_plus_defocus", "low_exposure", "screen_refraction_proxy"),
            )
        ),
        max_degradation_validation_rms_px=float(dataset.get("max_degradation_validation_rms_px", 0.004)),
        max_corner_refinement_rms_px=float(dataset.get("max_corner_refinement_rms_px", 0.003)),
        max_passive_validation_rms_px=float(dataset.get("max_passive_validation_rms_px", 0.20)),
    )


def rms_float(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.sqrt(np.mean(np.asarray(values, dtype=np.float64) ** 2)))


def percentile_float(values: list[float], percentile_value: float) -> float | None:
    if not values:
        return None
    return float(np.percentile(np.asarray(values, dtype=np.float64), percentile_value))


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
