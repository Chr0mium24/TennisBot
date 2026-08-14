#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from scipy.optimize import least_squares

from tennisbotcv.calibration.math_utils import percentile, rms
from tennisbotcv.calibration.simulation import camera_matrix_from_fov, make_camera_profile
from tennisbotcv.calibration.workflows.circle_grid_rehearsal import (
    CircleGridConfig,
    circle_object_points,
    generate_circle_poses,
)
from tennisbotcv.calibration.workflows.phase_pattern_rehearsal import degrade_to_gray
from tennisbotcv.calibration.detection import estimate_fringe_xy_center, estimate_phase_center
from tennisbotcv.calibration.imaging import (
    ISPConfig,
    PSFConfig,
    apply_imaging_chain_to_gray,
    apply_psf,
    linearize_gray,
)
from tennisbotcv.calibration.optimization import (
    affine_match,
    estimate_fringe_photometric_center,
    estimate_phase_photometric_center,
)
from tennisbotcv.calibration.targets.phase_render import (
    PhaseCondition,
    PhaseRunConfig,
    render_phase_circular_grating,
    render_phase_fringe_xy,
)


CALIBRATION_CRITERIA = (
    cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
    200,
    1e-12,
)

INTRINSIC_PARAMETER_NAMES = ["fx", "fy", "cx", "cy", "k1", "k2", "p1", "p2", "k3"]


@dataclass(frozen=True)
class ReprojectionRunConfig:
    profile: str
    width: int
    height: int
    cols: int
    rows: int
    spacing_m: float
    margin_m: float
    num_views: int
    seed: int
    coarse_noise_px: float
    coarse_radial_bias_px: float
    patch_size_px: int
    ring_pitch_px: float
    lowfreq_multiplier: float
    phase_steps: int
    refine_rounds: int
    validation_views: int
    cross_validation_folds: int
    observed_imaging_scenario: str
    observed_motion_blur_px: float
    observed_motion_angle_deg: float
    fit_imaging_candidates: tuple[str, ...]


@dataclass(frozen=True)
class ImagingModel:
    name: str
    phase_condition: PhaseCondition
    psf: PSFConfig
    linearization_isp: ISPConfig
    notes: str


@dataclass(frozen=True)
class ImagingCandidateSpec:
    family: str
    defocus_radius_px: float
    motion_blur_px: float | None = None
    motion_angle_deg: float | None = None


def main() -> int:
    return run_phase_grid_reprojection(parse_args())


def run_phase_grid_reprojection(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    run_config = ReprojectionRunConfig(
        profile=args.profile,
        width=args.width,
        height=args.height,
        cols=args.cols,
        rows=args.rows,
        spacing_m=args.spacing,
        margin_m=args.margin,
        num_views=args.num_views,
        seed=args.seed,
        coarse_noise_px=args.coarse_noise,
        coarse_radial_bias_px=args.coarse_radial_bias,
        patch_size_px=args.patch_size,
        ring_pitch_px=args.ring_pitch,
        lowfreq_multiplier=args.lowfreq_multiplier,
        phase_steps=args.phase_steps,
        refine_rounds=args.refine_rounds,
        validation_views=args.validation_views,
        cross_validation_folds=args.cross_validation_folds,
        observed_imaging_scenario=args.observed_imaging_scenario,
        observed_motion_blur_px=args.observed_motion_blur,
        observed_motion_angle_deg=args.observed_motion_angle,
        fit_imaging_candidates=parse_string_tuple(args.fit_imaging_candidates),
    )
    phase_config = PhaseRunConfig(
        patch_size_px=args.patch_size,
        repeats=0,
        disk_radius_px=args.disk_radius,
        ring_pitch_px=args.ring_pitch,
        lowfreq_multiplier=args.lowfreq_multiplier,
        edge_width_px=args.edge_width,
        center_jitter_px=0.0,
        phase_steps=args.phase_steps,
        seed=args.seed,
    )
    phase_condition = PhaseCondition(
        defocus_radius_px=args.defocus_radius,
        gaussian_sigma_px=args.gaussian_sigma,
        read_noise_e=args.read_noise,
        full_well_e=args.full_well,
        bit_depth=args.bit_depth,
        gamma=args.gamma,
        black_level=args.black_level,
        exposure=args.exposure,
        shot_noise=not args.no_shot_noise,
    )

    result = run_rehearsal(run_config, phase_config, phase_condition)
    (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    write_summary(output_dir / "summary.md", result)
    print(f"saved={output_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Simulate a target-reprojection loop for circular and orthogonal fringe phase control "
            "points: coarse calibration, projected ROI phase refinement, and recalibration."
        )
    )
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_grid_reprojection")
    parser.add_argument("--profile", choices=["wide", "tele"], default="wide")
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--height", type=int, default=540)
    parser.add_argument("--cols", type=int, default=6)
    parser.add_argument("--rows", type=int, default=4)
    parser.add_argument("--spacing", type=float, default=0.052)
    parser.add_argument("--margin", type=float, default=0.04)
    parser.add_argument("--num-views", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20260610)
    parser.add_argument("--coarse-noise", type=float, default=0.08)
    parser.add_argument("--coarse-radial-bias", type=float, default=0.08)
    parser.add_argument("--refine-rounds", type=int, default=1)
    parser.add_argument(
        "--validation-views",
        type=int,
        default=0,
        help="Hold out this many final views from calibration and report fixed-intrinsic validation residuals.",
    )
    parser.add_argument(
        "--cross-validation-folds",
        type=int,
        default=0,
        help="Run K-fold fixed-intrinsic validation across views after refinement.",
    )
    parser.add_argument("--patch-size", type=int, default=96)
    parser.add_argument("--disk-radius", type=float, default=15.0)
    parser.add_argument("--ring-pitch", type=float, default=10.0)
    parser.add_argument("--lowfreq-multiplier", type=float, default=2.0)
    parser.add_argument("--edge-width", type=float, default=0.8)
    parser.add_argument("--phase-steps", type=int, default=4)
    parser.add_argument("--defocus-radius", type=float, default=2.0)
    parser.add_argument("--gaussian-sigma", type=float, default=0.2)
    parser.add_argument("--read-noise", type=float, default=0.2)
    parser.add_argument("--full-well", type=float, default=9000.0)
    parser.add_argument("--bit-depth", type=int, default=10)
    parser.add_argument("--gamma", type=float, default=2.2)
    parser.add_argument("--exposure", type=float, default=0.9)
    parser.add_argument("--black-level", type=float, default=0.0)
    parser.add_argument("--no-shot-noise", action="store_true")
    parser.add_argument(
        "--observed-imaging-scenario",
        choices=["simple", "elliptic_defocus", "motion_plus_defocus", "gamma_blacklevel_mismatch"],
        default="simple",
        help="Observation-side local ROI PSF/ISP scenario for target-reprojection phase frames.",
    )
    parser.add_argument("--observed-motion-blur", type=float, default=5.0)
    parser.add_argument("--observed-motion-angle", type=float, default=22.0)
    parser.add_argument(
        "--fit-imaging-candidates",
        default="",
        help=(
            "Comma-separated prediction model candidates for the ROI photometric fringe method, "
            "for example simple:5,elliptic:5,motion:5 or motion:5:8:22. "
            "Empty uses simple:<observed defocus>."
        ),
    )
    return parser.parse_args()


def parse_string_tuple(raw: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def run_rehearsal(
    run_config: ReprojectionRunConfig,
    phase_config: PhaseRunConfig,
    phase_condition: PhaseCondition,
) -> dict[str, Any]:
    rng = np.random.default_rng(run_config.seed)
    profile = make_camera_profile(run_config.profile, run_config.width, run_config.height)
    camera_matrix_truth = camera_matrix_from_fov(profile)
    dist_coeffs_truth = np.asarray(profile.dist_coeffs, dtype=np.float64).reshape(-1, 1)
    grid_config = CircleGridConfig(
        cols=run_config.cols,
        rows=run_config.rows,
        spacing_m=run_config.spacing_m,
        radius_m=0.015,
        margin_m=run_config.margin_m,
        texture_pitch_px=100,
        print_edge_blur_px=0.0,
    )
    object_points = circle_object_points(grid_config)
    poses = generate_circle_poses(
        grid_config=grid_config,
        object_points=object_points,
        camera_matrix=camera_matrix_truth,
        dist_coeffs=dist_coeffs_truth,
        image_size=(run_config.width, run_config.height),
        count=run_config.num_views,
        rng=rng,
        profile_name=run_config.profile,
    )
    truth_points = [
        cv2.projectPoints(object_points, pose["rvec"], pose["tvec"], camera_matrix_truth, dist_coeffs_truth)[0]
        .reshape(-1, 2)
        .astype(np.float64)
        for pose in poses
    ]
    coarse_points = [
        add_coarse_detector_error(points, (run_config.width, run_config.height), run_config, rng)
        for points in truth_points
    ]

    methods: dict[str, Any] = {}
    methods["oracle_truth_points"] = evaluate_observations(
        name="oracle_truth_points",
        object_points=object_points,
        image_points=truth_points,
        truth_points=truth_points,
        camera_matrix_truth=camera_matrix_truth,
        image_size=(run_config.width, run_config.height),
        validation_views=run_config.validation_views,
        cross_validation_folds=run_config.cross_validation_folds,
    )
    coarse_eval = evaluate_observations(
        name="coarse_observation",
        object_points=object_points,
        image_points=coarse_points,
        truth_points=truth_points,
        camera_matrix_truth=camera_matrix_truth,
        image_size=(run_config.width, run_config.height),
        validation_views=run_config.validation_views,
        cross_validation_folds=run_config.cross_validation_folds,
    )
    methods["coarse_observation"] = coarse_eval

    refined_points, refinement_stats = run_reprojection_refinement(
        object_points=object_points,
        truth_points=truth_points,
        starting_points=coarse_points,
        starting_calibration=coarse_eval["calibration_raw"],
        camera_matrix_truth=camera_matrix_truth,
        image_size=(run_config.width, run_config.height),
        phase_config=phase_config,
        phase_condition=phase_condition,
        run_config=run_config,
        rounds=run_config.refine_rounds,
        rng=rng,
    )
    for name, points in refined_points.items():
        methods[name] = evaluate_observations(
            name=name,
            object_points=object_points,
            image_points=points,
            truth_points=truth_points,
            camera_matrix_truth=camera_matrix_truth,
            image_size=(run_config.width, run_config.height),
            validation_views=run_config.validation_views,
            cross_validation_folds=run_config.cross_validation_folds,
        )

    for method in methods.values():
        method.pop("calibration_raw", None)
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready",
        "run_config": asdict(run_config),
        "phase_condition": asdict(phase_condition),
        "truth": {
            "camera_matrix": camera_matrix_truth.tolist(),
            "dist_coeffs": dist_coeffs_truth.reshape(-1).tolist(),
        },
        "detection": {
            "views": len(poses),
            "points_per_view": int(len(object_points)),
            "total_points": int(len(poses) * len(object_points)),
        },
        "refinement": refinement_stats,
        "methods": methods,
    }


def add_coarse_detector_error(
    truth: np.ndarray,
    image_size: tuple[int, int],
    run_config: ReprojectionRunConfig,
    rng: np.random.Generator,
) -> np.ndarray:
    width, height = image_size
    center = np.asarray([(width - 1.0) / 2.0, (height - 1.0) / 2.0], dtype=np.float64)
    rel = truth - center
    norm = np.linalg.norm(rel, axis=1, keepdims=True)
    radial = rel / np.maximum(norm, 1e-9)
    normalized_radius = np.clip(norm / np.linalg.norm(center), 0.0, 1.0)
    bias = run_config.coarse_radial_bias_px * normalized_radius * radial
    noise = rng.normal(0.0, run_config.coarse_noise_px, size=truth.shape)
    return (truth + bias + noise).astype(np.float64)


def isp_from_phase_condition(condition: PhaseCondition) -> ISPConfig:
    return ISPConfig(
        read_noise_e=condition.read_noise_e,
        full_well_e=condition.full_well_e,
        shot_noise=condition.shot_noise,
        bit_depth=condition.bit_depth,
        gamma=condition.gamma,
        exposure=condition.exposure,
        black_level=condition.black_level,
    )


def make_imaging_model(
    name: str,
    condition: PhaseCondition,
    notes: str = "",
    default_motion_blur_px: float = 5.0,
    default_motion_angle_deg: float = 22.0,
) -> ImagingModel:
    spec = parse_imaging_candidate_spec(
        name,
        condition.defocus_radius_px,
        default_motion_blur_px=default_motion_blur_px,
        default_motion_angle_deg=default_motion_angle_deg,
    )
    family = spec.family
    defocus_radius = spec.defocus_radius_px
    family_aliases = {
        "elliptic_defocus": "elliptic",
        "motion_plus_defocus": "motion",
        "gamma_blacklevel_mismatch": "gamma_blacklevel",
    }
    family = family_aliases.get(family, family)
    model_condition = PhaseCondition(
        defocus_radius_px=defocus_radius,
        gaussian_sigma_px=condition.gaussian_sigma_px,
        read_noise_e=condition.read_noise_e,
        full_well_e=condition.full_well_e,
        bit_depth=condition.bit_depth,
        gamma=condition.gamma,
        black_level=condition.black_level,
        exposure=condition.exposure,
        shot_noise=condition.shot_noise,
    )
    base_isp = isp_from_phase_condition(model_condition)
    if family == "simple":
        psf = PSFConfig(defocus_radius_px=defocus_radius, gaussian_sigma_px=condition.gaussian_sigma_px)
        isp = base_isp
        model_notes = "circular defocus"
    elif family == "elliptic":
        psf = PSFConfig(
            defocus_radius_px=defocus_radius,
            defocus_ellipticity=0.62,
            defocus_angle_deg=28.0,
            gaussian_sigma_px=condition.gaussian_sigma_px,
        )
        isp = base_isp
        model_notes = "elliptic/astigmatic defocus"
    elif family == "motion":
        motion_blur_px = default_motion_blur_px if spec.motion_blur_px is None else spec.motion_blur_px
        motion_angle_deg = default_motion_angle_deg if spec.motion_angle_deg is None else spec.motion_angle_deg
        psf = PSFConfig(
            defocus_radius_px=defocus_radius,
            gaussian_sigma_px=condition.gaussian_sigma_px,
            motion_blur_px=motion_blur_px,
            motion_angle_deg=motion_angle_deg,
        )
        isp = base_isp
        model_notes = f"defocus plus motion blur length={motion_blur_px:g}px angle={motion_angle_deg:g}deg"
    elif family == "gamma_blacklevel":
        psf = PSFConfig(defocus_radius_px=defocus_radius, gaussian_sigma_px=condition.gaussian_sigma_px)
        isp = ISPConfig(
            read_noise_e=condition.read_noise_e,
            full_well_e=condition.full_well_e,
            shot_noise=condition.shot_noise,
            bit_depth=condition.bit_depth,
            gamma=1.8,
            exposure=condition.exposure,
            black_level=condition.black_level + 0.02,
        )
        model_notes = "gamma and black-level linearization mismatch"
    else:
        raise ValueError(f"Unknown imaging model family: {family}")
    model_name = f"{family}:{defocus_radius:g}"
    if family == "motion" and spec.motion_blur_px is not None:
        model_name = f"{model_name}:{spec.motion_blur_px:g}:{(spec.motion_angle_deg or default_motion_angle_deg):g}"
    return ImagingModel(
        name=model_name,
        phase_condition=model_condition,
        psf=psf,
        linearization_isp=isp,
        notes=notes or model_notes,
    )


def parse_imaging_candidate_spec(
    spec: str,
    default_defocus_radius: float,
    default_motion_blur_px: float = 5.0,
    default_motion_angle_deg: float = 22.0,
) -> ImagingCandidateSpec:
    if ":" not in spec:
        return ImagingCandidateSpec(spec.strip(), float(default_defocus_radius))
    parts = [part.strip() for part in spec.split(":")]
    family = parts[0]
    if not family:
        raise ValueError(f"Invalid imaging candidate spec: {spec}")
    defocus_radius = float(default_defocus_radius if len(parts) < 2 or not parts[1] else parts[1])
    motion_blur_px = None
    motion_angle_deg = None
    if family in {"motion", "motion_plus_defocus"} and len(parts) >= 3 and parts[2]:
        motion_blur_px = float(parts[2])
        motion_angle_deg = float(parts[3]) if len(parts) >= 4 and parts[3] else float(default_motion_angle_deg)
    elif family in {"motion", "motion_plus_defocus"} and len(parts) >= 4 and parts[3]:
        motion_blur_px = float(default_motion_blur_px)
        motion_angle_deg = float(parts[3])
    return ImagingCandidateSpec(family, defocus_radius, motion_blur_px, motion_angle_deg)


def make_prediction_candidates(
    run_config: ReprojectionRunConfig,
    condition: PhaseCondition,
) -> list[ImagingModel]:
    specs = run_config.fit_imaging_candidates or (f"simple:{condition.defocus_radius_px:g}",)
    return [make_imaging_model(spec, condition) for spec in specs]


def run_reprojection_refinement(
    object_points: np.ndarray,
    truth_points: list[np.ndarray],
    starting_points: list[np.ndarray],
    starting_calibration: tuple[Any, ...],
    camera_matrix_truth: np.ndarray,
    image_size: tuple[int, int],
    phase_config: PhaseRunConfig,
    phase_condition: PhaseCondition,
    run_config: ReprojectionRunConfig,
    rounds: int,
    rng: np.random.Generator,
) -> tuple[dict[str, list[np.ndarray]], dict[str, Any]]:
    observed_imaging = make_imaging_model(
        run_config.observed_imaging_scenario,
        phase_condition,
        default_motion_blur_px=run_config.observed_motion_blur_px,
        default_motion_angle_deg=run_config.observed_motion_angle_deg,
    )
    prediction_candidates = make_prediction_candidates(run_config, phase_condition)
    method_specs = {
        "phase_decode_reprojection": "decode",
        "phase_photometric_reprojection": "photometric",
        "phase_fringe_reprojection": "fringe_decode",
        "phase_photometric_fringe_reprojection": "fringe_photometric",
        "phase_photometric_fringe_candidate_reprojection": "fringe_photometric_candidate",
    }
    refined_points = {name: [points.copy() for points in starting_points] for name in method_specs}
    calibrations = {name: starting_calibration for name in method_specs}
    round_stats = []
    for round_index in range(max(rounds, 0)):
        round_row: dict[str, Any] = {"round": round_index}
        for name, refine_method in method_specs.items():
            refined_points[name], stats = refine_once(
                object_points=object_points,
                truth_points=truth_points,
                current_points=refined_points[name],
                calibration=calibrations[name],
                phase_config=phase_config,
                phase_condition=phase_condition,
                observed_imaging=observed_imaging,
                prediction_candidates=prediction_candidates,
                method=refine_method,
                rng=rng,
            )
            train_points, _, _, _ = split_validation_views(
                refined_points[name],
                truth_points,
                run_config.validation_views,
            )
            calibrations[name] = calibrate_points(
                object_points=object_points,
                image_points=train_points,
                image_size=image_size,
                camera_matrix_guess=camera_matrix_truth,
            )
            round_row[name] = stats
        round_stats.append(round_row)
    return refined_points, {
        "rounds": round_stats,
        "method_order": list(method_specs),
        "observed_imaging": {
            "name": observed_imaging.name,
            "psf": asdict(observed_imaging.psf),
            "linearization_isp": asdict(observed_imaging.linearization_isp),
            "notes": observed_imaging.notes,
        },
        "prediction_candidates": [
            {
                "name": candidate.name,
                "psf": asdict(candidate.psf),
                "linearization_isp": asdict(candidate.linearization_isp),
                "notes": candidate.notes,
            }
            for candidate in prediction_candidates
        ],
    }


def refine_once(
    object_points: np.ndarray,
    truth_points: list[np.ndarray],
    current_points: list[np.ndarray],
    calibration: tuple[Any, ...],
    phase_config: PhaseRunConfig,
    phase_condition: PhaseCondition,
    observed_imaging: ImagingModel,
    prediction_candidates: list[ImagingModel],
    method: str,
    rng: np.random.Generator,
) -> tuple[list[np.ndarray], dict[str, Any]]:
    _, camera_matrix, dist_coeffs, _, _ = calibration[:5]
    refined_views = []
    failures = 0
    roi_errors = []
    selected_candidate_counts: dict[str, int] = {}
    selected_candidate_residuals = []
    for truth, current in zip(truth_points, current_points):
        ok, rvec, tvec = cv2.solvePnP(
            object_points.astype(np.float32),
            current.astype(np.float32),
            camera_matrix,
            dist_coeffs,
            flags=cv2.SOLVEPNP_ITERATIVE,
        )
        if not ok:
            failures += len(current)
            refined_views.append(current.copy())
            continue
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        predicted = projected.reshape(-1, 2).astype(np.float64)
        refined = current.copy()
        for index, (truth_xy, predicted_xy) in enumerate(zip(truth, predicted)):
            estimate = refine_single_phase_point(
                truth_xy=truth_xy,
                predicted_xy=predicted_xy,
                phase_config=phase_config,
                phase_condition=phase_condition,
                observed_imaging=observed_imaging,
                prediction_candidates=prediction_candidates,
                method=method,
                rng=rng,
            )
            if estimate is None:
                failures += 1
                continue
            if isinstance(estimate, tuple):
                estimate_xy, selection = estimate
                selected_candidate_counts[selection["name"]] = selected_candidate_counts.get(selection["name"], 0) + 1
                selected_candidate_residuals.append(float(selection["residual_rms"]))
            else:
                estimate_xy = estimate
            refined[index] = estimate_xy
            roi_errors.append(float(np.linalg.norm(estimate_xy - truth_xy)))
        refined_views.append(refined)
    return refined_views, {
        "failures": failures,
        "failure_rate": safe_div(failures, len(current_points) * len(object_points)),
        "roi_center_rms_px": rms(roi_errors),
        "roi_center_p95_px": percentile(roi_errors, 95),
        "selected_candidate_counts": selected_candidate_counts,
        "selected_candidate_residual_rms": rms(selected_candidate_residuals),
    }


def refine_single_phase_point(
    truth_xy: np.ndarray,
    predicted_xy: np.ndarray,
    phase_config: PhaseRunConfig,
    phase_condition: PhaseCondition,
    observed_imaging: ImagingModel,
    prediction_candidates: list[ImagingModel],
    method: str,
    rng: np.random.Generator,
) -> np.ndarray | tuple[np.ndarray, dict[str, Any]] | None:
    half = phase_config.patch_size_px / 2.0
    origin = predicted_xy - half
    local_truth = truth_xy - origin
    local_initial = predicted_xy - origin
    margin = 8.0
    if np.any(local_truth < margin) or np.any(local_truth > phase_config.patch_size_px - margin):
        return None
    if method == "decode":
        frames = [
            degrade_phase_frame(frame, phase_config, phase_condition, observed_imaging, rng)
            for frame in render_phase_circular_grating(phase_config, local_truth)
        ]
        local_estimate = estimate_phase_center(frames, local_initial, phase_config.ring_pitch_px)
    elif method == "photometric":
        frames = [
            degrade_phase_frame(frame, phase_config, phase_condition, observed_imaging, rng)
            for frame in render_phase_circular_grating(phase_config, local_truth)
        ]
        local_estimate = estimate_phase_photometric_center(frames, local_initial, phase_config, phase_condition)
    elif method == "fringe_decode":
        frames = [
            degrade_phase_frame(frame, phase_config, phase_condition, observed_imaging, rng)
            for frame in render_phase_fringe_xy(phase_config, local_truth)
        ]
        local_estimate = estimate_fringe_xy_center(
            frames,
            local_initial,
            phase_config.ring_pitch_px,
            phase_config.phase_steps,
        )
    elif method == "fringe_photometric":
        frames = [
            degrade_phase_frame(frame, phase_config, phase_condition, observed_imaging, rng)
            for frame in render_phase_fringe_xy(phase_config, local_truth)
        ]
        local_estimate = estimate_fringe_photometric_center(frames, local_initial, phase_config, phase_condition)
    elif method == "fringe_photometric_candidate":
        frames = [
            degrade_phase_frame(frame, phase_config, phase_condition, observed_imaging, rng)
            for frame in render_phase_fringe_xy(phase_config, local_truth)
        ]
        candidate_estimate = estimate_fringe_photometric_candidate_center(
            phase_frames=frames,
            initial_center=local_initial,
            phase_config=phase_config,
            candidates=prediction_candidates,
        )
        if candidate_estimate is None:
            return None
        local_estimate, selection = candidate_estimate
        return origin + local_estimate, selection
    else:
        raise ValueError(method)
    if local_estimate is None:
        return None
    return origin + local_estimate


def degrade_phase_frame(
    linear: np.ndarray,
    phase_config: PhaseRunConfig,
    phase_condition: PhaseCondition,
    observed_imaging: ImagingModel,
    rng: np.random.Generator,
) -> np.ndarray:
    if observed_imaging.name.startswith("simple:"):
        return degrade_to_gray(linear, phase_config, phase_condition, rng)
    return apply_imaging_chain_to_gray(linear, observed_imaging.psf, observed_imaging.linearization_isp, rng)


def estimate_fringe_photometric_candidate_center(
    phase_frames: list[np.ndarray],
    initial_center: np.ndarray,
    phase_config: PhaseRunConfig,
    candidates: list[ImagingModel],
) -> tuple[np.ndarray, dict[str, Any]] | None:
    if len(phase_frames) != 2 * phase_config.phase_steps:
        return None
    direct_seed = estimate_fringe_xy_center(
        phase_frames=phase_frames,
        initial_center=initial_center,
        pitch_px=phase_config.ring_pitch_px,
        phase_steps=phase_config.phase_steps,
    )
    seed = initial_center if direct_seed is None else direct_seed
    best: tuple[float, np.ndarray, ImagingModel] | None = None
    for candidate in candidates:
        observed = np.stack([linearize_gray(frame, candidate.linearization_isp) for frame in phase_frames], axis=0)
        observed = observed[:, ::2, ::2]

        def residual(params: np.ndarray) -> np.ndarray:
            predicted = predict_fringe_observation_candidate(params[:2], phase_config, candidate)[:, ::2, ::2]
            values = []
            for obs_frame, pred_frame in zip(observed, predicted):
                fit = affine_match(pred_frame.reshape(-1), obs_frame.reshape(-1))
                matched = fit[0] * pred_frame + fit[1]
                values.append((obs_frame - matched).reshape(-1))
            return np.concatenate(values)

        result = least_squares(
            residual,
            seed,
            method="trf",
            max_nfev=120,
            x_scale=np.asarray([2.0, 2.0]),
            ftol=1e-10,
            xtol=1e-10,
            gtol=1e-10,
        )
        if not result.success:
            continue
        center = result.x[:2]
        if np.linalg.norm(center - initial_center) > 0.35 * phase_config.patch_size_px:
            continue
        final_residual = residual(center)
        residual_rms = float(np.sqrt(np.mean(final_residual * final_residual)))
        if best is None or residual_rms < best[0]:
            best = (residual_rms, center.astype(np.float64), candidate)
    if best is None:
        return None
    residual_rms, center, candidate = best
    return center, {
        "name": candidate.name,
        "residual_rms": residual_rms,
    }


def predict_fringe_observation_candidate(
    center: np.ndarray,
    phase_config: PhaseRunConfig,
    candidate: ImagingModel,
) -> np.ndarray:
    frames = []
    for linear in render_phase_fringe_xy(phase_config, center):
        frames.append(apply_psf(np.clip(linear, 0.0, 1.0).astype(np.float32), candidate.psf))
    return np.stack(frames, axis=0).astype(np.float64)


def evaluate_observations(
    name: str,
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    truth_points: list[np.ndarray],
    camera_matrix_truth: np.ndarray,
    image_size: tuple[int, int],
    validation_views: int = 0,
    cross_validation_folds: int = 0,
) -> dict[str, Any]:
    train_image_points, train_truth_points, validation_image_points, validation_truth_points = split_validation_views(
        image_points,
        truth_points,
        validation_views,
    )
    calibration = calibrate_points(
        object_points=object_points,
        image_points=train_image_points,
        image_size=image_size,
        camera_matrix_guess=camera_matrix_truth,
    )
    _, camera_matrix, dist_coeffs, rvecs, tvecs, std_intrinsics, _, per_view_errors = calibration
    center_errors = [
        float(value)
        for observed, truth in zip(image_points, truth_points)
        for value in np.linalg.norm(observed - truth, axis=1)
    ]
    reprojection_errors = []
    for observed, rvec, tvec in zip(train_image_points, rvecs, tvecs):
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        reprojection_errors.extend(np.linalg.norm(projected.reshape(-1, 2) - observed, axis=1).tolist())
    stability = calibration_stability_diagnostics(
        object_points=object_points,
        image_points=train_image_points,
        camera_matrix=camera_matrix,
        dist_coeffs=dist_coeffs,
        rvecs=rvecs,
        tvecs=tvecs,
    )
    per_view_list = [float(value) for value in np.asarray(per_view_errors, dtype=np.float64).reshape(-1)]
    return {
        "name": name,
        "center_truth_rms_px": rms(center_errors),
        "center_truth_p95_px": percentile(center_errors, 95),
        "center_truth_max_px": max(center_errors) if center_errors else None,
        "calibration": {
            "rms_px": float(calibration[0]),
            "computed_reprojection_rms_px": rms(reprojection_errors),
            "computed_reprojection_p95_px": percentile(reprojection_errors, 95),
            "fx_rel_error": safe_div(camera_matrix[0, 0] - camera_matrix_truth[0, 0], camera_matrix_truth[0, 0]),
            "fy_rel_error": safe_div(camera_matrix[1, 1] - camera_matrix_truth[1, 1], camera_matrix_truth[1, 1]),
            "cx_error_px": float(camera_matrix[0, 2] - camera_matrix_truth[0, 2]),
            "cy_error_px": float(camera_matrix[1, 2] - camera_matrix_truth[1, 2]),
            "opencv_std_intrinsics": map_intrinsic_values(std_intrinsics),
            "per_view_rms_px": per_view_list,
            "per_view_rms_max_px": max(per_view_list) if per_view_list else None,
            "per_view_rms_p95_px": percentile(per_view_list, 95),
            "stability": stability,
            "camera_matrix": camera_matrix.tolist(),
            "dist_coeffs": dist_coeffs.reshape(-1).tolist(),
        },
        "validation": validation_diagnostics(
            object_points=object_points,
            image_points=validation_image_points,
            truth_points=validation_truth_points,
            camera_matrix=camera_matrix,
            dist_coeffs=dist_coeffs,
        ),
        "cross_validation": cross_validation_diagnostics(
            object_points=object_points,
            image_points=image_points,
            truth_points=truth_points,
            camera_matrix_truth=camera_matrix_truth,
            image_size=image_size,
            folds=cross_validation_folds,
        ),
        "calibration_raw": calibration,
    }


def split_validation_views(
    image_points: list[np.ndarray],
    truth_points: list[np.ndarray],
    validation_views: int,
) -> tuple[list[np.ndarray], list[np.ndarray], list[np.ndarray], list[np.ndarray]]:
    validation_count = max(0, min(int(validation_views), max(0, len(image_points) - 3)))
    if validation_count <= 0:
        return image_points, truth_points, [], []
    split = len(image_points) - validation_count
    return (
        image_points[:split],
        truth_points[:split],
        image_points[split:],
        truth_points[split:],
    )


def validation_diagnostics(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    truth_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> dict[str, Any]:
    if not image_points:
        return summarize_validation_errors([], [], [], 0, 0)
    errors = collect_validation_errors(
        object_points=object_points,
        image_points=image_points,
        truth_points=truth_points,
        camera_matrix=camera_matrix,
        dist_coeffs=dist_coeffs,
    )
    return summarize_validation_errors(
        errors["reprojection"],
        errors["truth_projection"],
        errors["observation_truth"],
        errors["failures"],
        len(image_points),
    )


def collect_validation_errors(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    truth_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> dict[str, Any]:
    reprojection_errors = []
    truth_projection_errors = []
    observation_truth_errors = []
    failures = 0
    for observed, truth in zip(image_points, truth_points):
        observation_truth_errors.extend(np.linalg.norm(observed - truth, axis=1).tolist())
        ok, rvec, tvec = cv2.solvePnP(
            object_points.astype(np.float32),
            observed.astype(np.float32),
            camera_matrix,
            dist_coeffs,
            flags=cv2.SOLVEPNP_ITERATIVE,
        )
        if not ok:
            failures += 1
            continue
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        projected = projected.reshape(-1, 2)
        reprojection_errors.extend(np.linalg.norm(projected - observed, axis=1).tolist())
        truth_projection_errors.extend(np.linalg.norm(projected - truth, axis=1).tolist())
    return {
        "reprojection": reprojection_errors,
        "truth_projection": truth_projection_errors,
        "observation_truth": observation_truth_errors,
        "failures": failures,
    }


def summarize_validation_errors(
    reprojection_errors: list[float],
    truth_projection_errors: list[float],
    observation_truth_errors: list[float],
    failures: int,
    view_count: int,
) -> dict[str, Any]:
    return {
        "views": view_count,
        "reprojection_rms_px": rms(reprojection_errors),
        "reprojection_p95_px": percentile(reprojection_errors, 95),
        "truth_projection_rms_px": rms(truth_projection_errors),
        "truth_projection_p95_px": percentile(truth_projection_errors, 95),
        "observation_truth_rms_px": rms(observation_truth_errors),
        "observation_truth_p95_px": percentile(observation_truth_errors, 95),
        "solvepnp_failures": failures,
    }


def cross_validation_diagnostics(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    truth_points: list[np.ndarray],
    camera_matrix_truth: np.ndarray,
    image_size: tuple[int, int],
    folds: int,
) -> dict[str, Any]:
    view_count = len(image_points)
    fold_count = max(0, min(int(folds), view_count))
    if fold_count < 2 or view_count < 4:
        return {
            "folds_requested": int(folds),
            "folds_run": 0,
            "validation_views": 0,
            "reprojection_rms_px": None,
            "truth_projection_rms_px": None,
            "observation_truth_rms_px": None,
            "solvepnp_failures": 0,
            "folds": [],
        }
    reprojection_errors: list[float] = []
    truth_projection_errors: list[float] = []
    observation_truth_errors: list[float] = []
    failures = 0
    fold_rows = []
    validation_view_count = 0
    for fold_index in range(fold_count):
        validation_indices = [index for index in range(view_count) if index % fold_count == fold_index]
        train_indices = [index for index in range(view_count) if index not in validation_indices]
        if len(validation_indices) == 0 or len(train_indices) < 3:
            continue
        train_points = [image_points[index] for index in train_indices]
        validation_points = [image_points[index] for index in validation_indices]
        validation_truth = [truth_points[index] for index in validation_indices]
        calibration = calibrate_points(
            object_points=object_points,
            image_points=train_points,
            image_size=image_size,
            camera_matrix_guess=camera_matrix_truth,
        )
        _, camera_matrix, dist_coeffs = calibration[:3]
        errors = collect_validation_errors(
            object_points=object_points,
            image_points=validation_points,
            truth_points=validation_truth,
            camera_matrix=camera_matrix,
            dist_coeffs=dist_coeffs,
        )
        reprojection_errors.extend(errors["reprojection"])
        truth_projection_errors.extend(errors["truth_projection"])
        observation_truth_errors.extend(errors["observation_truth"])
        failures += int(errors["failures"])
        validation_view_count += len(validation_indices)
        fold_rows.append(
            {
                "fold": fold_index,
                "train_views": len(train_indices),
                "validation_views": len(validation_indices),
                "reprojection_rms_px": rms(errors["reprojection"]),
                "truth_projection_rms_px": rms(errors["truth_projection"]),
                "observation_truth_rms_px": rms(errors["observation_truth"]),
                "solvepnp_failures": int(errors["failures"]),
            }
        )
    summary = summarize_validation_errors(
        reprojection_errors,
        truth_projection_errors,
        observation_truth_errors,
        failures,
        validation_view_count,
    )
    return {
        "folds_requested": int(folds),
        "folds_run": len(fold_rows),
        "validation_views": validation_view_count,
        **{key: value for key, value in summary.items() if key != "views"},
        "folds": fold_rows,
    }


def calibrate_points(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    image_size: tuple[int, int],
    camera_matrix_guess: np.ndarray,
) -> tuple[Any, ...]:
    return cv2.calibrateCameraExtended(
        objectPoints=[object_points.astype(np.float32) for _ in image_points],
        imagePoints=[points.astype(np.float32) for points in image_points],
        imageSize=image_size,
        cameraMatrix=camera_matrix_guess.copy(),
        distCoeffs=np.zeros((5, 1), dtype=np.float64),
        flags=cv2.CALIB_USE_INTRINSIC_GUESS,
        criteria=CALIBRATION_CRITERIA,
    )


def calibration_stability_diagnostics(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: tuple[np.ndarray, ...],
    tvecs: tuple[np.ndarray, ...],
) -> dict[str, Any]:
    dist_count = int(np.asarray(dist_coeffs).size)
    intrinsic_count = 4 + dist_count
    view_count = len(image_points)
    parameter_count = intrinsic_count + 6 * view_count
    jacobian_blocks = []
    residual_blocks = []
    for view_index, (observed, rvec, tvec) in enumerate(zip(image_points, rvecs, tvecs)):
        projected, local_jacobian = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        residual_blocks.append((projected.reshape(-1, 2) - observed).reshape(-1))
        local = np.asarray(local_jacobian, dtype=np.float64)
        view_jacobian = np.zeros((local.shape[0], parameter_count), dtype=np.float64)
        view_jacobian[:, :intrinsic_count] = np.concatenate(
            [local[:, 6:10], local[:, 10 : 10 + dist_count]],
            axis=1,
        )
        extrinsic_offset = intrinsic_count + 6 * view_index
        view_jacobian[:, extrinsic_offset : extrinsic_offset + 3] = local[:, 0:3]
        view_jacobian[:, extrinsic_offset + 3 : extrinsic_offset + 6] = local[:, 3:6]
        jacobian_blocks.append(view_jacobian)
    if not jacobian_blocks:
        return {
            "residual_degrees_of_freedom": 0,
            "parameter_count": parameter_count,
            "jacobian_rank": 0,
            "jacobian_nullity": parameter_count,
            "normalized_condition_number": None,
            "max_intrinsic_abs_correlation": None,
            "max_intrinsic_correlation_pair": None,
            "jacobian_std_intrinsics": {},
        }
    jacobian = np.vstack(jacobian_blocks)
    residuals = np.concatenate(residual_blocks)
    column_norms = np.linalg.norm(jacobian, axis=0)
    active_columns = column_norms > 1e-12
    normalized_condition_number = None
    rank = 0
    if np.any(active_columns):
        normalized = jacobian[:, active_columns] / column_norms[active_columns][None, :]
        singular_values = np.linalg.svd(normalized, compute_uv=False)
        if singular_values.size:
            tolerance = np.finfo(np.float64).eps * max(normalized.shape) * float(singular_values[0])
            positive = singular_values[singular_values > tolerance]
            rank = int(len(positive))
            if len(positive):
                normalized_condition_number = float(positive[0] / positive[-1])
    dof = int(max(0, residuals.size - parameter_count))
    sigma2 = float(np.dot(residuals, residuals) / max(dof, 1))
    covariance = sigma2 * np.linalg.pinv(jacobian.T @ jacobian, rcond=1e-12)
    std_values = np.sqrt(np.maximum(np.diag(covariance), 0.0))
    intrinsic_std = {
        name: float(std_values[index])
        for index, name in enumerate(INTRINSIC_PARAMETER_NAMES[:intrinsic_count])
    }
    max_correlation, max_pair = intrinsic_correlation_summary(covariance[:intrinsic_count, :intrinsic_count])
    return {
        "residual_degrees_of_freedom": dof,
        "parameter_count": int(parameter_count),
        "jacobian_rank": rank,
        "jacobian_nullity": int(parameter_count - rank),
        "normalized_condition_number": normalized_condition_number,
        "max_intrinsic_abs_correlation": max_correlation,
        "max_intrinsic_correlation_pair": max_pair,
        "jacobian_std_intrinsics": intrinsic_std,
    }


def intrinsic_correlation_summary(covariance: np.ndarray) -> tuple[float | None, list[str] | None]:
    if covariance.size == 0:
        return None, None
    std = np.sqrt(np.maximum(np.diag(covariance), 0.0))
    denominator = np.outer(std, std)
    with np.errstate(divide="ignore", invalid="ignore"):
        correlation = np.divide(covariance, denominator, out=np.zeros_like(covariance), where=denominator > 0)
    np.fill_diagonal(correlation, 0.0)
    if not np.any(np.isfinite(correlation)):
        return None, None
    abs_corr = np.abs(correlation)
    flat_index = int(np.nanargmax(abs_corr))
    row, col = np.unravel_index(flat_index, abs_corr.shape)
    value = float(abs_corr[row, col])
    names = INTRINSIC_PARAMETER_NAMES[: covariance.shape[0]]
    return value, [names[row], names[col]]


def map_intrinsic_values(values: np.ndarray) -> dict[str, float]:
    flat = np.asarray(values, dtype=np.float64).reshape(-1)
    count = min(len(flat), len(INTRINSIC_PARAMETER_NAMES))
    return {name: float(flat[index]) for index, name in enumerate(INTRINSIC_PARAMETER_NAMES[:count])}


def safe_div(numerator: float, denominator: float) -> float:
    if denominator == 0.0:
        return 0.0
    return float(numerator / denominator)


def write_summary(path: Path, result: dict[str, Any]) -> None:
    lines = [
        "# Phase Grid Reprojection Rehearsal",
        "",
        f"- status: {result['status']}",
        f"- views: {result['detection']['views']}",
        f"- points per view: {result['detection']['points_per_view']}",
        f"- defocus radius: {result['phase_condition']['defocus_radius_px']:.2f} px",
        f"- observed imaging: {result['refinement']['observed_imaging']['name']}",
        f"- prediction candidates: {', '.join(candidate['name'] for candidate in result['refinement']['prediction_candidates'])}",
        f"- refine rounds: {result['run_config']['refine_rounds']}",
        f"- validation views: {result['run_config'].get('validation_views', 0)}",
        f"- cross-validation folds: {result['run_config'].get('cross_validation_folds', 0)}",
        "",
        "| method | center RMS px | center p95 px | calib RMS px | reproj RMS px | fx err | fy err |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, method in result["methods"].items():
        calibration = method["calibration"]
        lines.append(
            "| "
            + " | ".join(
                [
                    name,
                    format_optional(method["center_truth_rms_px"]),
                    format_optional(method["center_truth_p95_px"]),
                    f"{calibration['rms_px']:.6f}",
                    format_optional(calibration["computed_reprojection_rms_px"]),
                    f"{100.0 * calibration['fx_rel_error']:.6f}%",
                    f"{100.0 * calibration['fy_rel_error']:.6f}%",
                ]
            )
            + " |"
        )
    if result["run_config"].get("validation_views", 0) > 0:
        lines.extend(
            [
                "",
                "Held-out validation:",
                "",
                "| method | views | reproj RMS px | reproj p95 px | truth projection RMS px | obs-truth RMS px | solvePnP failures |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for name, method in result["methods"].items():
            validation = method.get("validation", {})
            lines.append(
                "| "
                + " | ".join(
                    [
                        name,
                        str(validation.get("views", 0)),
                        format_optional(validation.get("reprojection_rms_px")),
                        format_optional(validation.get("reprojection_p95_px")),
                        format_optional(validation.get("truth_projection_rms_px")),
                        format_optional(validation.get("observation_truth_rms_px")),
                        str(validation.get("solvepnp_failures", 0)),
                    ]
                )
                + " |"
            )
    if result["run_config"].get("cross_validation_folds", 0) > 1:
        lines.extend(
            [
                "",
                "Cross-validation:",
                "",
                "| method | folds | validation views | reproj RMS px | truth projection RMS px | obs-truth RMS px | solvePnP failures |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for name, method in result["methods"].items():
            cross_validation = method.get("cross_validation", {})
            lines.append(
                "| "
                + " | ".join(
                    [
                        name,
                        str(cross_validation.get("folds_run", 0)),
                        str(cross_validation.get("validation_views", 0)),
                        format_optional(cross_validation.get("reprojection_rms_px")),
                        format_optional(cross_validation.get("truth_projection_rms_px")),
                        format_optional(cross_validation.get("observation_truth_rms_px")),
                        str(cross_validation.get("solvepnp_failures", 0)),
                    ]
                )
                + " |"
            )
    lines.extend(
        [
            "",
            "Calibration stability diagnostics:",
            "",
            "| method | normalized condition | rank/nullity | fx std px | fy std px | max intrinsic corr | max view RMS px |",
            "|---|---:|---:|---:|---:|---|---:|",
        ]
    )
    for name, method in result["methods"].items():
        calibration = method["calibration"]
        stability = calibration["stability"]
        opencv_std = calibration["opencv_std_intrinsics"]
        corr_pair = stability["max_intrinsic_correlation_pair"]
        corr_label = (
            f"{format_optional(stability['max_intrinsic_abs_correlation'])} ({'/'.join(corr_pair)})"
            if corr_pair is not None
            else "nan"
        )
        lines.append(
            "| "
            + " | ".join(
                [
                    name,
                    format_scientific(stability["normalized_condition_number"]),
                    f"{stability['jacobian_rank']}/{stability['jacobian_nullity']}",
                    format_optional(opencv_std.get("fx")),
                    format_optional(opencv_std.get("fy")),
                    corr_label,
                    format_optional(calibration["per_view_rms_max_px"]),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "Refinement diagnostics:",
            "",
            "| round | method | ROI RMS px | ROI p95 px | failures | selected candidates | candidate residual RMS |",
            "|---:|---|---:|---:|---:|---|---:|",
        ]
    )
    for round_row in result["refinement"]["rounds"]:
        for name in result["refinement"].get("method_order", []):
            metrics = round_row[name]
            lines.append(
                "| "
                + " | ".join(
                    [
                        str(round_row["round"]),
                        name,
                        format_optional(metrics["roi_center_rms_px"]),
                        format_optional(metrics["roi_center_p95_px"]),
                        str(metrics["failures"]),
                        format_candidate_counts(metrics.get("selected_candidate_counts", {})),
                        format_optional(metrics.get("selected_candidate_residual_rms")),
                    ]
                )
                + " |"
            )
    lines.append("")
    lines.append(
        "Interpretation: this closes a circular/fringe active-pattern target-reprojection loop on synthetic phase-grid ROIs; it is not yet full-image photometric calibration."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: float | None) -> str:
    if value is None:
        return "nan"
    return f"{value:.6f}"


def format_candidate_counts(counts: dict[str, int]) -> str:
    if not counts:
        return ""
    return ", ".join(f"{name}:{count}" for name, count in sorted(counts.items()))


def format_scientific(value: float | None) -> str:
    if value is None:
        return "nan"
    return f"{value:.6e}"


if __name__ == "__main__":
    raise SystemExit(main())
