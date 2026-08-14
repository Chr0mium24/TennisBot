from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.calibration import MonoCalibrationResult
from camera_calib_lab.contracts.observations import ObservationSet, ObservationView
from camera_calib_lab.contracts.phase_route import (
    PhaseControlPointObservation,
    PhaseObservation,
    PhaseObservationView,
    PhaseRouteResult,
)
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.detection.phase.photometric import (
    CandidateImagingModel,
    FringePatchConfig,
    encode_candidate_frames,
    estimate_fringe_xy_center,
    estimate_photometric_candidate_center,
    render_fringe_xy_patch,
)
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.solvers import solver_registry


@dataclass(frozen=True)
class PhaseReprojectionRouteConfig:
    route_id: str = "phase_reprojection_route"
    seed: int = 20260612
    image_size: tuple[int, int] = (960, 540)
    cols: int = 6
    rows: int = 4
    spacing_m: float = 0.052
    view_count: int = 6
    validation_views: int = 1
    cross_validation_folds: int = 0
    coarse_noise_px: float = 0.08
    initial_noise_px: float = 0.6
    patch_size_px: int = 72
    pitch_px: float = 18.0
    phase_steps: int = 4
    center_jitter_px: float = 8.0
    observed_imaging: CandidateImagingModel = field(
        default_factory=lambda: CandidateImagingModel(
            name="elliptic:3.5",
            defocus_radius_px=3.5,
            defocus_ellipticity=0.62,
            defocus_angle_deg=28.0,
            gamma=2.2,
            exposure=0.9,
        )
    )
    fit_imaging_candidates: tuple[CandidateImagingModel, ...] = field(
        default_factory=lambda: (
            CandidateImagingModel(name="simple:0"),
            CandidateImagingModel(
                name="elliptic:3.5",
                defocus_radius_px=3.5,
                defocus_ellipticity=0.62,
                defocus_angle_deg=28.0,
                gamma=2.2,
                exposure=0.9,
            ),
        )
    )


@dataclass(frozen=True)
class PhaseReprojectionSweepConfig:
    route_id: str = "phase_reprojection_validation_sweep"
    seed: int = 20260612
    repeats: int = 2
    seed_step: int = 1009
    scenarios: tuple[str, ...] = ("elliptic_defocus", "mismatched_defocus")
    route_config: PhaseReprojectionRouteConfig = field(default_factory=PhaseReprojectionRouteConfig)
    max_validation_rms_ratio: float = 0.95
    max_calibration_rms_ratio: float = 0.95


@dataclass(frozen=True)
class PhaseReprojectionRun:
    route_result: PhaseRouteResult
    phase_observation: PhaseObservation
    observations: ObservationSet
    calibration: MonoCalibrationResult


def run_phase_reprojection_route(
    config: PhaseReprojectionRouteConfig,
    method_id: str,
) -> PhaseReprojectionRun:
    load_builtin_plugins()
    rng = np.random.default_rng(config.seed)
    patch_config = FringePatchConfig(
        patch_size_px=int(config.patch_size_px),
        pitch_px=float(config.pitch_px),
        phase_steps=int(config.phase_steps),
    )
    object_points = phase_grid_object_points(config.cols, config.rows, config.spacing_m)
    truth = truth_camera(config.image_size)
    phase_observation = synthesize_phase_observation(
        config=config,
        method_id=method_id,
        rng=rng,
        patch_config=patch_config,
        object_points=object_points,
        camera_matrix=truth["camera_matrix"],
        dist_coeffs=truth["dist_coeffs"],
    )
    observations = phase_observation_to_observation_set(phase_observation)
    calibration = solver_registry.get("mono.opencv_intrinsics").solve(training_observations(observations, config.validation_views))
    metrics = route_metrics(phase_observation, calibration)
    validation = held_out_validation(
        observations=observations,
        calibration=calibration,
        validation_views=config.validation_views,
    )
    if validation.get("validation_rms_px") is not None:
        metrics["held_out_validation_rms_px"] = validation["validation_rms_px"]
    if config.cross_validation_folds > 1:
        validation["cross_validation"] = cross_validation_metrics(observations, int(config.cross_validation_folds))
    gates = route_gates(metrics, validation)
    accepted = all(gate["accepted"] for gate in gates)
    route_result = PhaseRouteResult(
        route_id=config.route_id,
        method_id=method_id,
        status=ArtifactStatus.READY if accepted else ArtifactStatus.PARTIAL,
        accepted=accepted,
        dataset=route_dataset(config),
        metrics=metrics,
        validation=validation,
        gates=tuple(gates),
        failures=tuple(gate for gate in gates if not gate["accepted"]),
    )
    return PhaseReprojectionRun(
        route_result=route_result,
        phase_observation=phase_observation,
        observations=observations,
        calibration=calibration,
    )


def run_phase_reprojection_sweep(
    config: PhaseReprojectionSweepConfig,
    method_ids: tuple[str, ...],
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for scenario in config.scenarios:
        scenario_route = route_config_for_scenario(config.route_config, scenario)
        for repeat in range(int(config.repeats)):
            seed = int(config.seed + repeat * config.seed_step)
            for method_id in method_ids:
                run_config = replace_route_config(
                    scenario_route,
                    route_id=f"{config.route_id}:{scenario}:repeat{repeat + 1}",
                    seed=seed,
                )
                run = run_phase_reprojection_route(run_config, method_id)
                rows.append(
                    {
                        "scenario": scenario,
                        "repeat": repeat + 1,
                        "seed": seed,
                        "method": method_id,
                        "status": str(run.route_result.status),
                        "accepted": run.route_result.accepted,
                        "metrics": run.route_result.metrics,
                        "validation": run.route_result.validation,
                    }
                )
    summary = summarize_sweep_rows(rows)
    acceptance = sweep_acceptance(
        summary,
        max_validation_rms_ratio=float(config.max_validation_rms_ratio),
        max_calibration_rms_ratio=float(config.max_calibration_rms_ratio),
    )
    return {
        "schema_version": 1,
        "route_id": config.route_id,
        "status": "ready" if acceptance["accepted"] else "partial",
        "accepted": bool(acceptance["accepted"]),
        "rows": rows,
        "summary": summary,
        "acceptance": acceptance,
        "scenarios": list(config.scenarios),
        "methods": list(method_ids),
    }


def synthesize_phase_observation(
    config: PhaseReprojectionRouteConfig,
    method_id: str,
    rng: np.random.Generator,
    patch_config: FringePatchConfig,
    object_points: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> PhaseObservation:
    views: list[PhaseObservationView] = []
    poses = synthetic_view_poses(config.view_count)
    nominal_center = np.asarray([0.5 * config.patch_size_px, 0.5 * config.patch_size_px], dtype=np.float64)
    for view_index, (rvec, tvec) in enumerate(poses):
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        truth_image_points = projected.reshape(-1, 2)
        point_observations = []
        for point_index, (object_point, truth_image) in enumerate(zip(object_points, truth_image_points)):
            coarse_image = truth_image + rng.normal(0.0, config.coarse_noise_px, size=2)
            roi_truth = nominal_center + rng.uniform(-config.center_jitter_px, config.center_jitter_px, size=2)
            roi_initial = roi_truth + rng.normal(0.0, config.initial_noise_px, size=2)
            frames = encode_candidate_frames(render_fringe_xy_patch(roi_truth, patch_config), config.observed_imaging)
            roi_estimate: np.ndarray | None
            selected_candidate: str | None = None
            residual_rms: float | None = None
            if method_id == "phase.mono.photometric_candidate_reprojection":
                estimate = estimate_photometric_candidate_center(
                    frames,
                    roi_initial,
                    patch_config,
                    list(config.fit_imaging_candidates),
                )
                roi_estimate = None if estimate is None else np.asarray(estimate.center, dtype=np.float64)
                selected_candidate = None if estimate is None else estimate.candidate_name
                residual_rms = None if estimate is None else estimate.residual_rms
            else:
                roi_estimate = estimate_fringe_xy_center(frames, roi_initial, patch_config.pitch_px, patch_config.phase_steps)
            if roi_estimate is None:
                estimated_image = None
                roi_error = None
                accepted = False
                rejection_reason = "phase center estimate failed"
            else:
                roi_delta = roi_estimate - roi_truth
                estimated_image = truth_image + roi_delta
                roi_error = float(np.linalg.norm(roi_delta))
                accepted = True
                rejection_reason = None
            point_observations.append(
                PhaseControlPointObservation(
                    control_point_id=int(point_index),
                    object_point_m=tuple(float(value) for value in object_point.tolist()),
                    truth_image_point_px=(float(truth_image[0]), float(truth_image[1])),
                    coarse_image_point_px=(float(coarse_image[0]), float(coarse_image[1])),
                    estimated_image_point_px=None
                    if estimated_image is None
                    else (float(estimated_image[0]), float(estimated_image[1])),
                    roi_truth_center_px=(float(roi_truth[0]), float(roi_truth[1])),
                    roi_initial_center_px=(float(roi_initial[0]), float(roi_initial[1])),
                    roi_estimated_center_px=None
                    if roi_estimate is None
                    else (float(roi_estimate[0]), float(roi_estimate[1])),
                    roi_error_px=roi_error,
                    selected_candidate=selected_candidate,
                    photometric_residual_rms=residual_rms,
                    accepted=accepted,
                    rejection_reason=rejection_reason,
                )
            )
        views.append(
            PhaseObservationView(
                view_id=f"view{view_index + 1:03d}",
                camera_id="cam1",
                frame_paths=(),
                points=tuple(point_observations),
                metrics=phase_view_metrics(point_observations),
                accepted=any(point.accepted for point in point_observations),
            )
        )
    return PhaseObservation(
        observation_id=f"{config.route_id}:{method_id}",
        method_id=method_id,
        target_type="phase_screen",
        topology="mono",
        image_size=config.image_size,
        views=tuple(views),
        metadata={
            "route": "phase_reprojection",
            "seed": int(config.seed),
            "observed_imaging": config.observed_imaging.__dict__,
            "fit_imaging_candidates": [candidate.__dict__ for candidate in config.fit_imaging_candidates],
        },
    )


def phase_observation_to_observation_set(phase_observation: PhaseObservation) -> ObservationSet:
    views = []
    for view in phase_observation.accepted_views():
        points = view.accepted_points()
        views.append(
            ObservationView(
                view_id=view.view_id,
                camera_id=view.camera_id,
                frame_paths=view.frame_paths,
                object_points=tuple(point.object_point_m for point in points),
                image_points=tuple(point.estimated_image_point_px for point in points if point.estimated_image_point_px is not None),
                ids=tuple(point.control_point_id for point in points),
                accepted=True,
                quality=view.metrics,
            )
        )
    return ObservationSet(
        observation_id=phase_observation.observation_id,
        target_type=phase_observation.target_type,
        topology="mono",
        image_size=phase_observation.image_size,
        views=tuple(views),
        metadata={"source": "phase_route", "phase_observation_id": phase_observation.observation_id},
    )


def training_observations(observations: ObservationSet, validation_views: int) -> ObservationSet:
    validation_count = max(0, min(int(validation_views), max(0, len(observations.views) - 3)))
    if validation_count <= 0:
        return observations
    return ObservationSet(
        observation_id=f"{observations.observation_id}:train",
        target_type=observations.target_type,
        topology=observations.topology,
        image_size=observations.image_size,
        views=tuple(observations.views[:-validation_count]),
        metadata={**observations.metadata, "held_out_validation_views": validation_count},
    )


def held_out_validation(
    observations: ObservationSet,
    calibration: MonoCalibrationResult,
    validation_views: int,
) -> dict[str, Any]:
    validation_count = max(0, min(int(validation_views), max(0, len(observations.views) - 3)))
    if validation_count <= 0:
        return {"validation_views": 0, "validation_rms_px": None}
    if calibration.camera_matrix is None or calibration.dist_coeffs is None:
        return {"validation_views": validation_count, "validation_rms_px": None, "reason": "calibration unavailable"}
    camera_matrix = np.asarray(calibration.camera_matrix, dtype=np.float64)
    dist_coeffs = np.asarray(calibration.dist_coeffs, dtype=np.float64).reshape(-1, 1)
    errors: list[float] = []
    failures = 0
    for view in observations.views[-validation_count:]:
        object_points = np.asarray(view.object_points, dtype=np.float32)
        image_points = np.asarray(view.image_points, dtype=np.float32)
        ok, rvec, tvec = cv2.solvePnP(object_points, image_points, camera_matrix, dist_coeffs, flags=cv2.SOLVEPNP_ITERATIVE)
        if not ok:
            failures += 1
            continue
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        residual = projected.reshape(-1, 2) - image_points.reshape(-1, 2)
        errors.extend(np.linalg.norm(residual, axis=1).astype(float).tolist())
    return {
        "validation_views": validation_count,
        "validation_rms_px": rms(errors),
        "solvepnp_failures": failures,
    }


def cross_validation_metrics(observations: ObservationSet, folds: int) -> dict[str, Any]:
    fold_count = max(2, min(int(folds), len(observations.views)))
    rows = []
    for fold_index in range(fold_count):
        validation_indices = {index for index in range(len(observations.views)) if index % fold_count == fold_index}
        train_views = tuple(view for index, view in enumerate(observations.views) if index not in validation_indices)
        validation_count = len(validation_indices)
        if len(train_views) < 3 or validation_count == 0:
            continue
        train = ObservationSet(
            observation_id=f"{observations.observation_id}:cv{fold_index + 1}",
            target_type=observations.target_type,
            topology=observations.topology,
            image_size=observations.image_size,
            views=train_views,
            metadata=observations.metadata,
        )
        calibration = solver_registry.get("mono.opencv_intrinsics").solve(train)
        ordered_views = tuple(
            [view for index, view in enumerate(observations.views) if index not in validation_indices]
            + [view for index, view in enumerate(observations.views) if index in validation_indices]
        )
        validation = held_out_validation(
            ObservationSet(
                observation_id=observations.observation_id,
                target_type=observations.target_type,
                topology=observations.topology,
                image_size=observations.image_size,
                views=ordered_views,
                metadata=observations.metadata,
            ),
            calibration,
            validation_count,
        )
        rows.append({"fold": fold_index + 1, **validation})
    values = [float(row["validation_rms_px"]) for row in rows if row.get("validation_rms_px") is not None]
    return {"folds": rows, "validation_rms_px": rms(values)}


def route_metrics(phase_observation: PhaseObservation, calibration: MonoCalibrationResult) -> dict[str, Any]:
    points = [point for view in phase_observation.views for point in view.points]
    accepted = [point for point in points if point.accepted and point.roi_error_px is not None]
    roi_errors = [float(point.roi_error_px) for point in accepted if point.roi_error_px is not None]
    residuals = [
        float(point.photometric_residual_rms)
        for point in accepted
        if point.photometric_residual_rms is not None
    ]
    selected_counts: dict[str, int] = {}
    for point in accepted:
        if point.selected_candidate is not None:
            selected_counts[point.selected_candidate] = selected_counts.get(point.selected_candidate, 0) + 1
    return {
        "detection_success_rate": len(accepted) / max(1, len(points)),
        "view_count": len(phase_observation.views),
        "accepted_views": len(phase_observation.accepted_views()),
        "control_point_count": len(points),
        "accepted_control_point_count": len(accepted),
        "roi_center_rms_px": rms(roi_errors),
        "roi_center_p95_px": percentile(roi_errors, 95),
        "roi_center_max_px": max(roi_errors) if roi_errors else None,
        "photometric_residual_rms": rms(residuals),
        "selected_candidate_counts": selected_counts,
        **calibration.metrics,
    }


def route_gates(metrics: dict[str, Any], validation: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "name": "phase_points_detected",
            "accepted": float(metrics.get("detection_success_rate") or 0.0) >= 0.95,
            "value": metrics.get("detection_success_rate"),
            "threshold": 0.95,
        },
        {
            "name": "calibration_ready",
            "accepted": metrics.get("calibration_rms_px") is not None,
            "value": metrics.get("calibration_rms_px"),
        },
        {
            "name": "held_out_validation_available",
            "accepted": validation.get("validation_views", 0) == 0 or validation.get("validation_rms_px") is not None,
            "value": validation.get("validation_rms_px"),
        },
    ]


def route_config_for_scenario(config: PhaseReprojectionRouteConfig, scenario: str) -> PhaseReprojectionRouteConfig:
    if scenario == "elliptic_defocus":
        observed = CandidateImagingModel(
            name="elliptic:3.5",
            defocus_radius_px=3.5,
            defocus_ellipticity=0.62,
            defocus_angle_deg=28.0,
            gamma=2.2,
            exposure=0.9,
        )
        candidates = (
            CandidateImagingModel(name="simple:0"),
            observed,
        )
    elif scenario == "mismatched_defocus":
        observed = CandidateImagingModel(
            name="elliptic:4.5",
            defocus_radius_px=4.5,
            defocus_ellipticity=0.70,
            defocus_angle_deg=18.0,
            gamma=2.2,
            exposure=0.9,
        )
        candidates = (
            CandidateImagingModel(name="simple:0"),
            CandidateImagingModel(
                name="elliptic:3.5",
                defocus_radius_px=3.5,
                defocus_ellipticity=0.62,
                defocus_angle_deg=28.0,
                gamma=2.2,
                exposure=0.9,
            ),
            observed,
        )
    else:
        raise ValueError(f"unsupported phase route scenario: {scenario}")
    return replace_route_config(config, observed_imaging=observed, fit_imaging_candidates=candidates)


def summarize_sweep_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for method in sorted({row["method"] for row in rows}):
        method_rows = [row for row in rows if row["method"] == method]
        summary[method] = {
            "runs": len(method_rows),
            "accepted_runs": sum(1 for row in method_rows if row["accepted"]),
            "calibration_rms_px": rms(metric_values(method_rows, "calibration_rms_px")),
            "validation_rms_px": rms(metric_values(method_rows, "held_out_validation_rms_px")),
            "roi_center_rms_px": rms(metric_values(method_rows, "roi_center_rms_px")),
            "detection_success_rate": float(np.mean(metric_values(method_rows, "detection_success_rate")))
            if metric_values(method_rows, "detection_success_rate")
            else None,
        }
    return summary


def sweep_acceptance(
    summary: dict[str, Any],
    max_validation_rms_ratio: float,
    max_calibration_rms_ratio: float,
) -> dict[str, Any]:
    baseline = summary.get("phase.mono.reprojection.strict", {})
    candidate = summary.get("phase.mono.photometric_candidate_reprojection", {})
    validation_ratio = safe_ratio(candidate.get("validation_rms_px"), baseline.get("validation_rms_px"))
    calibration_ratio = safe_ratio(candidate.get("calibration_rms_px"), baseline.get("calibration_rms_px"))
    checks = [
        {
            "name": "photometric_validation_improves",
            "accepted": validation_ratio is not None and validation_ratio <= max_validation_rms_ratio,
            "ratio": validation_ratio,
            "threshold": max_validation_rms_ratio,
        },
        {
            "name": "photometric_calibration_improves",
            "accepted": calibration_ratio is not None and calibration_ratio <= max_calibration_rms_ratio,
            "ratio": calibration_ratio,
            "threshold": max_calibration_rms_ratio,
        },
    ]
    return {
        "accepted": all(check["accepted"] for check in checks),
        "checks": checks,
        "validation_rms_ratio": validation_ratio,
        "calibration_rms_ratio": calibration_ratio,
    }


def metric_values(rows: list[dict[str, Any]], key: str) -> list[float]:
    values = []
    for row in rows:
        value = row.get("metrics", {}).get(key)
        if value is not None:
            values.append(float(value))
    return values


def safe_ratio(numerator: Any, denominator: Any) -> float | None:
    if numerator is None or denominator is None:
        return None
    denominator_float = float(denominator)
    if abs(denominator_float) <= 1e-12:
        return None
    return float(numerator) / denominator_float


def route_dataset(config: PhaseReprojectionRouteConfig) -> dict[str, Any]:
    return {
        "source": "synthetic_phase_reprojection_route",
        "topology": "mono",
        "seed": int(config.seed),
        "image_size": list(config.image_size),
        "view_count": int(config.view_count),
        "validation_views": int(config.validation_views),
        "cols": int(config.cols),
        "rows": int(config.rows),
        "spacing_m": float(config.spacing_m),
        "observed_imaging": config.observed_imaging.__dict__,
        "fit_imaging_candidates": [candidate.__dict__ for candidate in config.fit_imaging_candidates],
    }


def phase_view_metrics(points: list[PhaseControlPointObservation]) -> dict[str, Any]:
    errors = [float(point.roi_error_px) for point in points if point.roi_error_px is not None]
    return {
        "accepted_control_points": len(errors),
        "control_points": len(points),
        "roi_center_rms_px": rms(errors),
        "roi_center_p95_px": percentile(errors, 95),
    }


def synthetic_view_poses(view_count: int) -> list[tuple[np.ndarray, np.ndarray]]:
    poses = []
    for index in range(int(view_count)):
        angle = index - (view_count - 1) / 2.0
        rvec = np.asarray([0.055 * angle, -0.040 * angle, 0.018 * angle], dtype=np.float64)
        tvec = np.asarray(
            [
                0.016 * np.sin(index),
                0.014 * np.cos(index * 0.7),
                0.72 + 0.035 * index,
            ],
            dtype=np.float64,
        )
        poses.append((rvec, tvec))
    return poses


def phase_grid_object_points(cols: int, rows: int, spacing_m: float) -> np.ndarray:
    points = np.zeros((int(cols) * int(rows), 3), dtype=np.float32)
    for row in range(int(rows)):
        for col in range(int(cols)):
            index = row * int(cols) + col
            points[index, 0] = (col - (int(cols) - 1) / 2.0) * float(spacing_m)
            points[index, 1] = (row - (int(rows) - 1) / 2.0) * float(spacing_m)
    return points


def truth_camera(image_size: tuple[int, int]) -> dict[str, np.ndarray]:
    width, height = image_size
    return {
        "camera_matrix": np.asarray(
            [
                [760.0, 0.0, width / 2.0],
                [0.0, 755.0, height / 2.0],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        ),
        "dist_coeffs": np.zeros((5, 1), dtype=np.float64),
    }


def rms(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.sqrt(np.mean(np.asarray(values, dtype=np.float64) ** 2)))


def percentile(values: list[float], value: float) -> float | None:
    if not values:
        return None
    return float(np.percentile(np.asarray(values, dtype=np.float64), value))


def replace_route_config(config: PhaseReprojectionRouteConfig, **updates: Any) -> PhaseReprojectionRouteConfig:
    values = {
        "route_id": config.route_id,
        "seed": config.seed,
        "image_size": config.image_size,
        "cols": config.cols,
        "rows": config.rows,
        "spacing_m": config.spacing_m,
        "view_count": config.view_count,
        "validation_views": config.validation_views,
        "cross_validation_folds": config.cross_validation_folds,
        "coarse_noise_px": config.coarse_noise_px,
        "initial_noise_px": config.initial_noise_px,
        "patch_size_px": config.patch_size_px,
        "pitch_px": config.pitch_px,
        "phase_steps": config.phase_steps,
        "center_jitter_px": config.center_jitter_px,
        "observed_imaging": config.observed_imaging,
        "fit_imaging_candidates": config.fit_imaging_candidates,
    }
    values.update(updates)
    return PhaseReprojectionRouteConfig(**values)
