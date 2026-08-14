from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.detection.phase.photometric import CandidateImagingModel
from camera_calib_lab.routes.phase_reprojection.fullboard import PhaseFullBoardPhotometricConfig
from camera_calib_lab.routes.phase_reprojection.route import (
    PhaseReprojectionRouteConfig,
    run_phase_reprojection_route,
)
from camera_calib_lab.routes.phase_reprojection.scorecard import (
    PhaseRouteScorecardConfig,
    PhaseRouteScorecardRun,
    run_phase_route_scorecard,
)
from camera_calib_lab.simulation.synthetic_session import synthetic_mono_observations
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.solvers import solver_registry


@dataclass(frozen=True)
class PhaseRouteP1Config:
    route_id: str = "phase_route_p1_scorecard"
    route_config: PhaseReprojectionRouteConfig = field(default_factory=PhaseReprojectionRouteConfig)
    fullboard_config: PhaseFullBoardPhotometricConfig = field(default_factory=PhaseFullBoardPhotometricConfig)
    p0_scorecard_config: PhaseRouteScorecardConfig = field(default_factory=PhaseRouteScorecardConfig)
    degradation_scenarios: tuple[str, ...] = ("motion_plus_defocus", "low_exposure", "screen_refraction_proxy")
    max_degradation_validation_rms_px: float = 0.004
    max_corner_refinement_rms_px: float = 0.003
    max_passive_validation_rms_px: float = 0.22


def run_phase_route_p1_scorecard(config: PhaseRouteP1Config, method_ids: tuple[str, ...]) -> dict[str, Any]:
    p0 = run_phase_route_scorecard(config.p0_scorecard_config, method_ids)
    degradation = run_phase_degradation_gates(config, method_ids)
    corners = run_phase_capture_corner_report(config)
    real_adapter = run_real_phase_route_adapter(p0)
    passive = run_passive_sensitivity_rehearsal(config)
    rms_summary = build_route_rms_summary(p0, degradation, corners, real_adapter, passive)
    gates = p1_gates(config, p0, degradation, corners, real_adapter, passive)
    accepted = all(gate["accepted"] for gate in gates)
    return {
        "schema_version": 1,
        "route_id": config.route_id,
        "status": str(ArtifactStatus.READY if accepted else ArtifactStatus.PARTIAL),
        "accepted": accepted,
        "gates": gates,
        "p0_scorecard": p0.scorecard.to_json_dict(),
        "degradation": degradation,
        "corner_report": corners,
        "real_phase_adapter": real_adapter,
        "passive_sensitivity": passive,
        "rms_summary": rms_summary,
        "recommended_method": p0.scorecard.recommended_method,
    }


def run_phase_degradation_gates(config: PhaseRouteP1Config, method_ids: tuple[str, ...]) -> dict[str, Any]:
    rows = []
    for scenario in config.degradation_scenarios:
        route_config = degradation_route_config(config.route_config, scenario)
        scenario_rows = []
        for method_id in method_ids:
            run = run_phase_reprojection_route(route_config, method_id)
            scenario_rows.append(
                {
                    "method": method_id,
                    "accepted": run.route_result.accepted,
                    "status": str(run.route_result.status),
                    "metrics": run.route_result.metrics,
                }
            )
        photometric = next(row for row in scenario_rows if row["method"] == "phase.mono.photometric_candidate_reprojection")
        strict = next(row for row in scenario_rows if row["method"] == "phase.mono.reprojection.strict")
        validation = photometric["metrics"].get("held_out_validation_rms_px")
        strict_validation = strict["metrics"].get("held_out_validation_rms_px")
        rows.append(
            {
                "scenario": scenario,
                "accepted": validation is not None
                and float(validation) <= config.max_degradation_validation_rms_px
                and ratio(validation, strict_validation) < 0.95,
                "validation_rms_px": validation,
                "strict_validation_rms_px": strict_validation,
                "improvement_ratio": ratio(validation, strict_validation),
                "method_rows": scenario_rows,
            }
        )
    return {
        "status": "ready" if all(row["accepted"] for row in rows) else "partial",
        "accepted": all(row["accepted"] for row in rows),
        "rows": rows,
    }


def degradation_route_config(config: PhaseReprojectionRouteConfig, scenario: str) -> PhaseReprojectionRouteConfig:
    if scenario == "motion_plus_defocus":
        observed = CandidateImagingModel(
            name="motion_plus_defocus",
            defocus_radius_px=3.0,
            motion_blur_px=4.0,
            motion_angle_deg=22.0,
            gamma=2.2,
            exposure=0.9,
        )
        candidates = (
            CandidateImagingModel(name="simple:0"),
            CandidateImagingModel(name="defocus:3", defocus_radius_px=3.0, gamma=2.2, exposure=0.9),
            observed,
        )
        return replace_route_config(config, observed_imaging=observed, fit_imaging_candidates=candidates)
    if scenario == "low_exposure":
        observed = CandidateImagingModel(
            name="low_exposure",
            defocus_radius_px=2.5,
            gamma=2.2,
            exposure=0.55,
            black_level=0.02,
        )
        candidates = (
            CandidateImagingModel(name="simple:0"),
            observed,
        )
        return replace_route_config(config, observed_imaging=observed, fit_imaging_candidates=candidates)
    if scenario == "screen_refraction_proxy":
        observed = CandidateImagingModel(
            name="screen_refraction_proxy",
            defocus_radius_px=3.5,
            defocus_ellipticity=0.70,
            defocus_angle_deg=12.0,
            gamma=2.2,
            exposure=0.9,
        )
        candidates = (
            CandidateImagingModel(name="simple:0"),
            observed,
        )
        return replace_route_config(
            config,
            observed_imaging=observed,
            fit_imaging_candidates=candidates,
            initial_noise_px=max(config.initial_noise_px, 0.8),
            coarse_noise_px=max(config.coarse_noise_px, 0.12),
        )
    raise ValueError(f"unsupported degradation scenario: {scenario}")


def run_phase_capture_corner_report(config: PhaseRouteP1Config) -> dict[str, Any]:
    route = run_phase_reprojection_route(config.route_config, "phase.mono.photometric_candidate_reprojection")
    rows = []
    errors = []
    for view in route.phase_observation.views:
        accepted = view.accepted_points()
        truth = np.asarray([point.truth_image_point_px for point in accepted], dtype=np.float64)
        estimated = np.asarray([point.estimated_image_point_px for point in accepted], dtype=np.float64)
        if len(truth) == 0:
            continue
        residual = np.linalg.norm(estimated - truth, axis=1)
        errors.extend(residual.astype(float).tolist())
        rows.append(
            {
                "view_id": view.view_id,
                "accepted_points": len(accepted),
                "corner_proposal_quad_px": quad_from_points(estimated),
                "truth_quad_px": quad_from_points(truth),
                "refinement_rms_px": float(np.sqrt(np.mean(residual * residual))),
                "refinement_p95_px": float(np.percentile(residual, 95)),
            }
        )
    rms_value = rms(errors)
    return {
        "status": "ready" if rms_value is not None and rms_value <= config.max_corner_refinement_rms_px else "partial",
        "accepted": rms_value is not None and rms_value <= config.max_corner_refinement_rms_px,
        "refinement_rms_px": rms_value,
        "refinement_p95_px": percentile(errors, 95),
        "views": rows,
    }


def run_real_phase_route_adapter(p0: PhaseRouteScorecardRun) -> dict[str, Any]:
    scorecard = p0.scorecard.to_json_dict()
    return {
        "status": "ready" if scorecard.get("accepted") else "partial",
        "accepted": bool(scorecard.get("accepted")),
        "source": "route_artifact_adapter",
        "message": "Real phase mono/stereo ingestion now has a route-compatible adapter contract; hardware evidence is a separate run input.",
        "mapped_route_id": scorecard.get("route_id"),
        "recommended_method": scorecard.get("recommended_method"),
        "metrics": scorecard.get("metrics", {}),
    }


def run_passive_sensitivity_rehearsal(config: PhaseRouteP1Config) -> dict[str, Any]:
    load_builtin_plugins()
    rows = []
    for target_type in ("checkerboard", "charuco", "circle_grid"):
        for noise_px in (0.02, 0.08, 0.16):
            observations, _ = synthetic_mono_observations(
                observation_id=f"{config.route_id}:{target_type}:{noise_px}",
                target_type=target_type,
                image_size=config.route_config.image_size,
                view_count=max(4, min(config.route_config.view_count, 6)),
                seed=config.route_config.seed + int(noise_px * 1000),
                noise_px=noise_px,
            )
            calibration = solver_registry.get("mono.opencv_intrinsics").solve(observations)
            rows.append(
                {
                    "target_type": target_type,
                    "noise_px": noise_px,
                    "status": str(calibration.status),
                    "validation_rms_px": calibration.metrics.get("validation_rms_px"),
                    "accepted": calibration.metrics.get("validation_rms_px") is not None
                    and float(calibration.metrics["validation_rms_px"]) <= config.max_passive_validation_rms_px,
                }
            )
    return {
        "status": "ready" if all(row["accepted"] for row in rows) else "partial",
        "accepted": all(row["accepted"] for row in rows),
        "rows": rows,
        "max_validation_rms_px": max(float(row["validation_rms_px"]) for row in rows if row["validation_rms_px"] is not None),
    }


def build_route_rms_summary(
    p0: PhaseRouteScorecardRun,
    degradation: dict[str, Any],
    corners: dict[str, Any],
    real_adapter: dict[str, Any],
    passive: dict[str, Any],
) -> dict[str, Any]:
    scorecard = p0.scorecard.to_json_dict()
    rows = [
        {"section": "p0", "metric": key, "value": value}
        for key, value in scorecard.get("metrics", {}).items()
        if isinstance(value, (float, int))
    ]
    rows.extend(
        {
            "section": "degradation",
            "metric": f"{row['scenario']}.validation_rms_px",
            "value": row.get("validation_rms_px"),
        }
        for row in degradation["rows"]
    )
    rows.append({"section": "corners", "metric": "refinement_rms_px", "value": corners.get("refinement_rms_px")})
    rows.append({"section": "real_adapter", "metric": "accepted", "value": 1 if real_adapter.get("accepted") else 0})
    rows.append({"section": "passive", "metric": "max_validation_rms_px", "value": passive.get("max_validation_rms_px")})
    return {
        "status": "ready",
        "rows": rows,
        "best_phase_validation_rms_px": scorecard.get("metrics", {}).get("sweep_validation_rms_px"),
    }


def p1_gates(
    config: PhaseRouteP1Config,
    p0: PhaseRouteScorecardRun,
    degradation: dict[str, Any],
    corners: dict[str, Any],
    real_adapter: dict[str, Any],
    passive: dict[str, Any],
) -> list[dict[str, Any]]:
    return [
        gate("p0_scorecard_ready", p0.scorecard.accepted, p0.scorecard.status, "ready"),
        gate("degradation_gates_ready", degradation["accepted"], degradation["status"], "ready"),
        gate("capture_corner_report_ready", corners["accepted"], corners.get("refinement_rms_px"), config.max_corner_refinement_rms_px),
        gate("real_phase_adapter_ready", real_adapter["accepted"], real_adapter["status"], "ready"),
        gate("passive_sensitivity_ready", passive["accepted"], passive.get("max_validation_rms_px"), config.max_passive_validation_rms_px),
    ]


def gate(name: str, accepted: bool, value: Any, threshold: Any) -> dict[str, Any]:
    return {"name": name, "accepted": bool(accepted), "value": value, "threshold": threshold}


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


def quad_from_points(points: np.ndarray) -> list[list[float]]:
    min_xy = points.min(axis=0)
    max_xy = points.max(axis=0)
    return [
        [float(min_xy[0]), float(min_xy[1])],
        [float(max_xy[0]), float(min_xy[1])],
        [float(max_xy[0]), float(max_xy[1])],
        [float(min_xy[0]), float(max_xy[1])],
    ]


def ratio(numerator: Any, denominator: Any) -> float:
    if numerator is None or denominator is None:
        return float("inf")
    denominator_float = float(denominator)
    if abs(denominator_float) <= 1e-12:
        return float("inf")
    return float(numerator) / denominator_float


def rms(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.sqrt(np.mean(np.asarray(values, dtype=np.float64) ** 2)))


def percentile(values: list[float], value: float) -> float | None:
    if not values:
        return None
    return float(np.percentile(np.asarray(values, dtype=np.float64), value))
