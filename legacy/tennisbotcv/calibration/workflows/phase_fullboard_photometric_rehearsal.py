#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from scipy.optimize import minimize

from tennisbotcv.calibration.workflows.charuco_rehearsal import RenderCondition, apply_sensor_isp, percentile, rms  # noqa: E402
from tennisbotcv.calibration.imaging import (  # noqa: E402
    ISPConfig,
    PSFConfig,
    apply_imaging_chain_to_gray,
    apply_psf,
    apply_screen_refraction_surrogate,
    linearize_gray,
)
from tennisbotcv.calibration.optimization import affine_match  # noqa: E402
from tennisbotcv.calibration.detection import (  # noqa: E402
    estimate_fringe_xy_center,
    estimate_multifrequency_fringe_xy_center,
    estimate_phase_center,
)
from tennisbotcv.calibration.targets.phase_schema import (  # noqa: E402
    ACTIVE_PATTERNS,
    photometric_frame_indices,
    photometric_frame_policy as schema_photometric_frame_policy,
    split_multifrequency_fringe_frames,
)
from tennisbotcv.calibration.targets.phase_render import PhaseCondition, apply_defocus  # noqa: E402


@dataclass(frozen=True)
class FullBoardRunConfig:
    width: int
    height: int
    cols: int
    rows: int
    board_spacing_px: float
    board_margin_px: float
    active_pattern: str
    ring_pitch_px: float
    lowfreq_multiplier: float
    phase_steps: int
    coarse_noise_px: float
    seed: int
    residual_stride: int
    residual_mode: str
    phase_residual_weight: float
    optimization_scales: tuple[float, ...]
    fit_defocus_candidates_px: tuple[float, ...]
    fit_imaging_candidates: tuple[str, ...]
    observed_imaging_scenario: str
    grid_validation_patch_px: int
    grid_validation_max_image_rms_px: float


@dataclass(frozen=True)
class ObservedImagingConfig:
    name: str
    psf: PSFConfig
    isp: ISPConfig
    notes: str
    screen_refraction_px: float = 0.0


@dataclass(frozen=True)
class PredictionImagingConfig:
    name: str
    phase_condition: PhaseCondition
    psf: PSFConfig
    linearization_isp: ISPConfig
    notes: str


def main() -> int:
    return run_phase_fullboard_photometric_rehearsal(parse_args())


def run_phase_fullboard_photometric_rehearsal(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    image_dir = output_dir / "images"
    if not args.no_images:
        image_dir.mkdir(parents=True, exist_ok=True)

    if args.sensitivity != "none":
        results = run_sensitivity(args, output_dir)
        (output_dir / "sensitivity_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        write_sensitivity_summary(output_dir / "summary.md", results)
        print(f"saved={output_dir}")
        return 0

    run_config = FullBoardRunConfig(
        width=args.width,
        height=args.height,
        cols=args.cols,
        rows=args.rows,
        board_spacing_px=args.board_spacing,
        board_margin_px=args.board_margin,
        active_pattern=args.active_pattern,
        ring_pitch_px=args.ring_pitch,
        lowfreq_multiplier=args.lowfreq_multiplier,
        phase_steps=args.phase_steps,
        coarse_noise_px=args.coarse_noise,
        seed=args.seed,
        residual_stride=args.residual_stride,
        residual_mode=args.residual_mode,
        phase_residual_weight=args.phase_residual_weight,
        optimization_scales=parse_scales(args.optimization_scales),
        fit_defocus_candidates_px=parse_float_tuple(args.fit_defocus_candidates),
        fit_imaging_candidates=parse_string_tuple(args.fit_imaging_candidates),
        observed_imaging_scenario=args.observed_imaging_scenario,
        grid_validation_patch_px=args.grid_validation_patch,
        grid_validation_max_image_rms_px=args.grid_validation_max_image_rms,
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
    result = run_rehearsal(run_config, phase_condition, image_dir, not args.no_images)
    (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    write_summary(output_dir / "summary.md", result)
    print(f"saved={output_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Render a full circular or orthogonal-fringe phase board image and refine the board "
            "homography with full-frame photometric residuals."
        )
    )
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_fullboard_photometric")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=360)
    parser.add_argument("--cols", type=int, default=6)
    parser.add_argument("--rows", type=int, default=4)
    parser.add_argument("--board-spacing", type=float, default=70.0)
    parser.add_argument("--board-margin", type=float, default=58.0)
    parser.add_argument(
        "--active-pattern",
        choices=ACTIVE_PATTERNS,
        default="circular",
    )
    parser.add_argument("--ring-pitch", type=float, default=11.0)
    parser.add_argument("--lowfreq-multiplier", type=float, default=4.0)
    parser.add_argument("--phase-steps", type=int, default=4)
    parser.add_argument("--coarse-noise", type=float, default=1.2)
    parser.add_argument("--seed", type=int, default=20260610)
    parser.add_argument("--residual-stride", type=int, default=3)
    parser.add_argument("--residual-mode", choices=["intensity", "phase", "hybrid"], default="intensity")
    parser.add_argument("--phase-residual-weight", type=float, default=0.35)
    parser.add_argument(
        "--optimization-scales",
        default="1.0",
        help="Comma-separated coarse-to-fine image scales, for example 0.25,0.5,1.0.",
    )
    parser.add_argument(
        "--fit-defocus-candidates",
        default="",
        help=(
            "Comma-separated prediction-time defocus radii to scan as PSF nuisance parameters. "
            "Empty means use the observed defocus radius as a known model parameter."
        ),
    )
    parser.add_argument(
        "--fit-imaging-candidates",
        default="",
        help=(
            "Comma-separated prediction model candidates, for example simple:4,elliptic:5,motion:5. "
            "When set, this supersedes --fit-defocus-candidates and scans PSF/ISP model families."
        ),
    )
    parser.add_argument(
        "--observed-imaging-scenario",
        choices=[
            "simple",
            "elliptic_defocus",
            "motion_plus_defocus",
            "isp_sharpen_denoise",
            "low_light_noisy",
            "gamma_blacklevel_mismatch",
            "screen_refraction_weak",
            "screen_refraction_strong",
        ],
        default="simple",
        help=(
            "Observation-side PSF/ISP scenario. The photometric predictor still uses the normal "
            "PhaseCondition/defocus-candidate model, so non-simple scenarios test model mismatch."
        ),
    )
    parser.add_argument(
        "--grid-validation-patch",
        type=int,
        default=48,
        help="Board-space patch size for phase grid consistency validation.",
    )
    parser.add_argument(
        "--grid-validation-max-image-rms",
        type=float,
        default=0.25,
        help="Reject grid-consistency gated results above this independent phase-grid image RMS.",
    )
    parser.add_argument("--sensitivity", choices=["none", "ring_pitch_fast"], default="none")
    parser.add_argument("--sensitivity-ring-pitches", default="11,16,20,28")
    parser.add_argument("--defocus-radius", type=float, default=2.0)
    parser.add_argument("--gaussian-sigma", type=float, default=0.2)
    parser.add_argument("--read-noise", type=float, default=0.2)
    parser.add_argument("--full-well", type=float, default=9000.0)
    parser.add_argument("--bit-depth", type=int, default=10)
    parser.add_argument("--gamma", type=float, default=2.2)
    parser.add_argument("--exposure", type=float, default=0.9)
    parser.add_argument("--black-level", type=float, default=0.0)
    parser.add_argument("--no-shot-noise", action="store_true")
    parser.add_argument("--no-images", action="store_true")
    return parser.parse_args()


def run_sensitivity(args: argparse.Namespace, output_dir: Path) -> list[dict[str, Any]]:
    if args.sensitivity != "ring_pitch_fast":
        raise ValueError(args.sensitivity)
    ring_pitches = [float(item) for item in args.sensitivity_ring_pitches.split(",") if item.strip()]
    defocus_values = [2.0, 5.0]
    results = []
    total = len(ring_pitches) * len(defocus_values)
    index = 0
    for defocus in defocus_values:
        for ring_pitch in ring_pitches:
            index += 1
            print(f"[{index}/{total}] defocus={defocus:.1f}px ring_pitch={ring_pitch:.1f}px", flush=True)
            run_config = FullBoardRunConfig(
                width=args.width,
                height=args.height,
                cols=args.cols,
                rows=args.rows,
                board_spacing_px=args.board_spacing,
                board_margin_px=args.board_margin,
                active_pattern=args.active_pattern,
                ring_pitch_px=ring_pitch,
                lowfreq_multiplier=args.lowfreq_multiplier,
                phase_steps=args.phase_steps,
                coarse_noise_px=args.coarse_noise,
                seed=args.seed,
                residual_stride=args.residual_stride,
                residual_mode=args.residual_mode,
                phase_residual_weight=args.phase_residual_weight,
                optimization_scales=parse_scales(args.optimization_scales),
                fit_defocus_candidates_px=parse_float_tuple(args.fit_defocus_candidates),
                fit_imaging_candidates=parse_string_tuple(args.fit_imaging_candidates),
                observed_imaging_scenario=args.observed_imaging_scenario,
                grid_validation_patch_px=args.grid_validation_patch,
                grid_validation_max_image_rms_px=args.grid_validation_max_image_rms,
            )
            phase_condition = PhaseCondition(
                defocus_radius_px=defocus,
                gaussian_sigma_px=args.gaussian_sigma,
                read_noise_e=args.read_noise,
                full_well_e=args.full_well,
                bit_depth=args.bit_depth,
                gamma=args.gamma,
                black_level=args.black_level,
                exposure=args.exposure,
                shot_noise=not args.no_shot_noise,
            )
            result = run_rehearsal(run_config, phase_condition, output_dir / "_images", False)
            results.append(result)
    return results


def parse_scales(raw: str) -> tuple[float, ...]:
    scales = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        value = float(item)
        if value <= 0.0 or value > 1.0:
            raise ValueError(f"optimization scale must be in (0, 1]: {value}")
        scales.append(value)
    if not scales:
        return (1.0,)
    return tuple(scales)


def parse_float_tuple(raw: str) -> tuple[float, ...]:
    values = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        values.append(float(item))
    return tuple(values)


def parse_string_tuple(raw: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def run_rehearsal(
    run_config: FullBoardRunConfig,
    phase_condition: PhaseCondition,
    image_dir: Path,
    write_images: bool,
) -> dict[str, Any]:
    rng = np.random.default_rng(run_config.seed)
    observed_imaging = make_observed_imaging_config(run_config.observed_imaging_scenario, phase_condition)
    texture_frames, board_points, board_corners = render_board_phase_texture(run_config)
    truth_corners = make_truth_image_corners(run_config)
    truth_homography = homography_from_corners(board_corners, truth_corners)
    truth_centers = warp_points(board_points, truth_homography)

    observed_frames = []
    for frame in texture_frames:
        projected = cv2.warpPerspective(
            frame,
            truth_homography,
            (run_config.width, run_config.height),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0.52,
        )
        projected = apply_screen_refraction_surrogate(
            projected,
            truth_corners,
            observed_imaging.screen_refraction_px,
        )
        observed_frames.append(degrade_full_frame(projected, phase_condition, observed_imaging, rng))

    noisy_centers = truth_centers + rng.normal(0.0, run_config.coarse_noise_px, size=truth_centers.shape)
    coarse_homography, _ = cv2.findHomography(board_points.astype(np.float64), noisy_centers.astype(np.float64), method=0)
    if coarse_homography is None:
        raise RuntimeError("Failed to initialize coarse homography.")
    coarse_corners = warp_points(board_corners, coarse_homography)
    coarse_summary = summarize_projection(coarse_corners, noisy_centers, truth_corners, truth_centers)
    coarse_grid_validation = phase_grid_consistency_validation(
        observed_frames=observed_frames,
        board_points=board_points,
        board_corners=board_corners,
        image_corners=coarse_corners,
        run_config=run_config,
    )
    candidate_payloads = optimize_defocus_candidates(
        texture_frames=texture_frames,
        observed_frames=observed_frames,
        board_corners=board_corners,
        board_points=board_points,
        initial_corners=coarse_corners,
        coarse_summary=coarse_summary,
        coarse_grid_validation=coarse_grid_validation,
        truth_corners=truth_corners,
        truth_centers=truth_centers,
        run_config=run_config,
        observed_phase_condition=phase_condition,
    )
    selected_payload = min(
        candidate_payloads,
        key=lambda item: item["optimization"]["final_residual_rms"],
    )
    optimized_corners = selected_payload["optimized_corners"]
    optimized_centers = selected_payload["optimized_centers"]
    optimized_summary = selected_payload["summary"]
    selected_model_condition = selected_payload["model_phase_condition"]
    selected_model_imaging = selected_payload["model_imaging_config"]
    candidate_results = format_defocus_candidate_results(candidate_payloads, selected_payload)
    geometry_gate = selected_payload["optimization"]["geometry_gate"]
    grid_gate = selected_payload["optimization"]["grid_consistency_gate"]

    if write_images:
        write_debug_images(
            image_dir=image_dir,
            observed_frames=observed_frames,
            texture_frames=texture_frames,
            board_corners=board_corners,
            truth_corners=truth_corners,
            coarse_corners=coarse_corners,
            optimized_corners=optimized_corners,
            run_config=run_config,
            model_imaging=selected_model_imaging,
        )

    methods = {
        "coarse_detector_points": coarse_summary,
        "fullboard_photometric": optimized_summary,
        "geometry_gated_result": optimized_summary if geometry_gate["accepted"] else coarse_summary,
        "grid_consistency_gated_result": optimized_summary if grid_gate["accepted"] else coarse_summary,
    }
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready",
        "run_config": asdict(run_config),
        "phase_condition": asdict(phase_condition),
        "observed_imaging": {
            "name": observed_imaging.name,
            "psf": asdict(observed_imaging.psf),
            "isp": asdict(observed_imaging.isp),
            "notes": observed_imaging.notes,
            "screen_refraction_px": float(observed_imaging.screen_refraction_px),
        },
        "prediction_phase_condition": asdict(selected_model_condition),
        "prediction_imaging": {
            "name": selected_model_imaging.name,
            "psf": asdict(selected_model_imaging.psf),
            "linearization_isp": asdict(selected_model_imaging.linearization_isp),
            "notes": selected_model_imaging.notes,
        },
        "optimization": {
            **selected_payload["optimization"],
            "frame_policy": photometric_frame_policy(run_config),
            "geometry_gate": geometry_gate,
            "grid_consistency_gate": grid_gate,
            "grid_validation": {
                "coarse_detector_points": coarse_grid_validation,
                "fullboard_photometric": selected_payload["grid_validation"],
            },
            "defocus_model_selection": {
                "enabled": bool(run_config.fit_defocus_candidates_px or run_config.fit_imaging_candidates),
                "selected_by": "lowest_final_residual_rms",
                "true_observed_defocus_radius_px": float(phase_condition.defocus_radius_px),
                "selected_model_defocus_radius_px": float(selected_model_condition.defocus_radius_px),
                "selected_model_name": selected_model_imaging.name,
                "candidates": candidate_results,
            },
        },
        "truth": {
            "board_size_px": [
                float(board_corners[1, 0] - board_corners[0, 0]),
                float(board_corners[2, 1] - board_corners[1, 1]),
            ],
            "image_corners": truth_corners.tolist(),
        },
        "methods": methods,
    }


def render_board_phase_texture(
    run_config: FullBoardRunConfig,
) -> tuple[list[np.ndarray], np.ndarray, np.ndarray]:
    board_w = 2.0 * run_config.board_margin_px + (run_config.cols - 1) * run_config.board_spacing_px
    board_h = 2.0 * run_config.board_margin_px + (run_config.rows - 1) * run_config.board_spacing_px
    width = int(round(board_w))
    height = int(round(board_h))
    centers = []
    for row in range(run_config.rows):
        for col in range(run_config.cols):
            centers.append(
                [
                    run_config.board_margin_px + col * run_config.board_spacing_px,
                    run_config.board_margin_px + row * run_config.board_spacing_px,
                ]
            )
    center_array = np.asarray(centers, dtype=np.float64)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)
    dx_stack = xx[None, :, :] - center_array[:, 0, None, None]
    dy_stack = yy[None, :, :] - center_array[:, 1, None, None]
    radii = np.hypot(dx_stack, dy_stack)
    nearest_index = np.argmin(radii, axis=0)
    nearest = np.take_along_axis(radii, nearest_index[None, :, :], axis=0)[0]
    nearest_dx = np.take_along_axis(dx_stack, nearest_index[None, :, :], axis=0)[0]
    nearest_dy = np.take_along_axis(dy_stack, nearest_index[None, :, :], axis=0)[0]
    envelope = np.exp(-0.5 * (nearest / (0.48 * run_config.board_spacing_px)) ** 4)
    omega = 2.0 * math.pi / run_config.ring_pitch_px
    frames = []
    if run_config.active_pattern == "circular":
        for step in range(run_config.phase_steps):
            phase = 2.0 * math.pi * step / run_config.phase_steps
            frame = 0.52 + 0.36 * envelope * np.cos(omega * nearest + phase)
            frames.append(np.clip(frame.astype(np.float32), 0.0, 1.0))
    elif run_config.active_pattern in {"fringe_xy", "fringe_xy_multifrequency"}:
        frequency_pitches = [run_config.ring_pitch_px]
        if run_config.active_pattern == "fringe_xy_multifrequency":
            frequency_pitches = [run_config.ring_pitch_px * run_config.lowfreq_multiplier, run_config.ring_pitch_px]
        for pitch in frequency_pitches:
            axis_omega = 2.0 * math.pi / pitch
            for axis_values in [nearest_dx, nearest_dy]:
                for step in range(run_config.phase_steps):
                    phase = 2.0 * math.pi * step / run_config.phase_steps
                    frame = 0.52 + 0.36 * envelope * np.cos(axis_omega * axis_values + phase)
                    frames.append(np.clip(frame.astype(np.float32), 0.0, 1.0))
    else:
        raise ValueError(run_config.active_pattern)
    corners = np.asarray(
        [
            [0.0, 0.0],
            [board_w - 1.0, 0.0],
            [board_w - 1.0, board_h - 1.0],
            [0.0, board_h - 1.0],
        ],
        dtype=np.float64,
    )
    return frames, center_array, corners


def make_truth_image_corners(run_config: FullBoardRunConfig) -> np.ndarray:
    width = float(run_config.width)
    height = float(run_config.height)
    return np.asarray(
        [
            [0.27 * width, 0.22 * height],
            [0.75 * width, 0.16 * height],
            [0.79 * width, 0.78 * height],
            [0.23 * width, 0.83 * height],
        ],
        dtype=np.float64,
    )


def homography_from_corners(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    homography, _ = cv2.findHomography(source.astype(np.float64), target.astype(np.float64), method=0)
    if homography is None:
        raise RuntimeError("Failed to estimate homography from corners.")
    return homography


def warp_points(points: np.ndarray, homography: np.ndarray) -> np.ndarray:
    return cv2.perspectiveTransform(points.reshape(-1, 1, 2).astype(np.float64), homography).reshape(-1, 2)


def make_observed_imaging_config(name: str, condition: PhaseCondition) -> ObservedImagingConfig:
    base_isp = isp_from_phase_condition(condition)
    if name == "simple":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=base_isp,
            notes="Matched observation model: circular defocus plus simple sensor/ISP chain.",
        )
    if name == "elliptic_defocus":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(
                defocus_radius_px=condition.defocus_radius_px,
                defocus_ellipticity=0.62,
                defocus_angle_deg=28.0,
                gaussian_sigma_px=condition.gaussian_sigma_px,
            ),
            isp=base_isp,
            notes="Observation has astigmatic/elliptic defocus while prediction remains circular.",
        )
    if name == "motion_plus_defocus":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(
                defocus_radius_px=condition.defocus_radius_px,
                gaussian_sigma_px=condition.gaussian_sigma_px,
                motion_blur_px=5.0,
                motion_angle_deg=22.0,
            ),
            isp=base_isp,
            notes="Observation includes motion smear that is absent from the prediction PSF.",
        )
    if name == "isp_sharpen_denoise":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=replace(base_isp, denoise_sigma_px=0.7, sharpen_amount=0.7, sharpen_sigma_px=1.1, row_noise_e=0.8, prnu_sigma=0.006),
            notes="Observation includes denoise, unsharp masking, row noise, and PRNU.",
        )
    if name == "low_light_noisy":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=replace(base_isp, full_well_e=2500.0, read_noise_e=max(condition.read_noise_e, 4.5), row_noise_e=1.0, dsnu_e=0.8),
            notes="Observation uses low full-well with stronger read/row/fixed-pattern noise.",
        )
    if name == "gamma_blacklevel_mismatch":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=replace(base_isp, gamma=1.8, black_level=condition.black_level + 0.02),
            notes="Observation gamma and black level differ from the photometric prediction model.",
        )
    if name == "screen_refraction_weak":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=base_isp,
            notes=(
                "Observation includes a weak cover-glass/screen refraction surrogate: "
                "a subpixel non-homographic warp that the prediction model does not explain."
            ),
            screen_refraction_px=0.08,
        )
    if name == "screen_refraction_strong":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=base_isp,
            notes=(
                "Observation includes a strong cover-glass/screen refraction surrogate: "
                "a subpixel non-homographic warp that the prediction model does not explain."
            ),
            screen_refraction_px=0.24,
        )
    raise ValueError(f"Unknown observed imaging scenario: {name}")


def make_prediction_imaging_candidates(
    run_config: FullBoardRunConfig,
    condition: PhaseCondition,
) -> list[PredictionImagingConfig]:
    if run_config.fit_imaging_candidates:
        return [
            make_prediction_imaging_config(spec, condition)
            for spec in run_config.fit_imaging_candidates
        ]
    candidate_defocus = run_config.fit_defocus_candidates_px or (condition.defocus_radius_px,)
    return [
        make_prediction_imaging_config(f"simple:{defocus_radius:g}", condition)
        for defocus_radius in candidate_defocus
    ]


def make_prediction_imaging_config(spec: str, condition: PhaseCondition) -> PredictionImagingConfig:
    family, defocus_radius = parse_imaging_candidate_spec(spec, condition.defocus_radius_px)
    model_condition = replace(condition, defocus_radius_px=defocus_radius)
    base_isp = isp_from_phase_condition(model_condition)
    family_aliases = {
        "elliptic_defocus": "elliptic",
        "motion_plus_defocus": "motion",
        "isp_sharpen_denoise": "isp_sharpen",
        "gamma_blacklevel_mismatch": "gamma_blacklevel",
    }
    family = family_aliases.get(family, family)
    if family == "simple":
        psf = PSFConfig(defocus_radius_px=defocus_radius, gaussian_sigma_px=condition.gaussian_sigma_px)
        isp = base_isp
        notes = "Prediction assumes circular defocus and simple linearization."
    elif family == "elliptic":
        psf = PSFConfig(
            defocus_radius_px=defocus_radius,
            defocus_ellipticity=0.62,
            defocus_angle_deg=28.0,
            gaussian_sigma_px=condition.gaussian_sigma_px,
        )
        isp = base_isp
        notes = "Prediction includes elliptic/astigmatic defocus."
    elif family == "motion":
        psf = PSFConfig(
            defocus_radius_px=defocus_radius,
            gaussian_sigma_px=condition.gaussian_sigma_px,
            motion_blur_px=5.0,
            motion_angle_deg=22.0,
        )
        isp = base_isp
        notes = "Prediction includes circular defocus plus motion smear."
    elif family == "isp_sharpen":
        psf = PSFConfig(defocus_radius_px=defocus_radius, gaussian_sigma_px=condition.gaussian_sigma_px)
        isp = replace(base_isp, denoise_sigma_px=0.7, sharpen_amount=0.7, sharpen_sigma_px=1.1, row_noise_e=0.8, prnu_sigma=0.006)
        notes = "Prediction uses the sharpen/denoise ISP linearization metadata; non-linear ISP effects are still not fully invertible."
    elif family == "gamma_blacklevel":
        psf = PSFConfig(defocus_radius_px=defocus_radius, gaussian_sigma_px=condition.gaussian_sigma_px)
        isp = replace(base_isp, gamma=1.8, black_level=condition.black_level + 0.02)
        notes = "Prediction linearizes with the gamma/black-level mismatch model."
    else:
        raise ValueError(f"Unknown imaging candidate family: {family}")
    return PredictionImagingConfig(
        name=f"{family}:{defocus_radius:g}",
        phase_condition=model_condition,
        psf=psf,
        linearization_isp=isp,
        notes=notes,
    )


def parse_imaging_candidate_spec(spec: str, default_defocus_radius: float) -> tuple[str, float]:
    if ":" not in spec:
        return spec.strip(), float(default_defocus_radius)
    family, value = spec.split(":", 1)
    family = family.strip()
    value = value.strip()
    if not family:
        raise ValueError(f"Invalid imaging candidate spec: {spec}")
    return family, float(default_defocus_radius if not value else value)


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


def degrade_full_frame(
    linear: np.ndarray,
    condition: PhaseCondition,
    observed_imaging: ObservedImagingConfig,
    rng: np.random.Generator,
) -> np.ndarray:
    if observed_imaging.name != "simple":
        return apply_imaging_chain_to_gray(linear, observed_imaging.psf, observed_imaging.isp, rng)
    blurred = apply_defocus(linear, condition.defocus_radius_px)
    if condition.gaussian_sigma_px > 0:
        blurred = cv2.GaussianBlur(blurred, (0, 0), condition.gaussian_sigma_px)
    render_condition = RenderCondition(
        blur_sigma_px=0.0,
        motion_blur_px=0,
        read_noise_e=condition.read_noise_e,
        full_well_e=condition.full_well_e,
        shot_noise=condition.shot_noise,
        bit_depth=condition.bit_depth,
        gamma=condition.gamma,
        exposure=condition.exposure,
        black_level=condition.black_level,
        vignetting=0.0,
        jpeg_quality=0,
        distortion_scale=1.0,
    )
    bgr = apply_sensor_isp(np.clip(blurred, 0.0, 1.0).astype(np.float32), render_condition, rng)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)


def optimize_defocus_candidates(
    texture_frames: list[np.ndarray],
    observed_frames: list[np.ndarray],
    board_corners: np.ndarray,
    board_points: np.ndarray,
    initial_corners: np.ndarray,
    coarse_summary: dict[str, Any],
    coarse_grid_validation: dict[str, Any],
    truth_corners: np.ndarray,
    truth_centers: np.ndarray,
    run_config: FullBoardRunConfig,
    observed_phase_condition: PhaseCondition,
) -> list[dict[str, Any]]:
    payloads = []
    optimization_texture_frames, optimization_observed_frames = photometric_optimization_frames(
        texture_frames,
        observed_frames,
        run_config,
    )
    for model_imaging_config in make_prediction_imaging_candidates(run_config, observed_phase_condition):
        optimized_corners, optimization = optimize_fullboard_homography(
            texture_frames=optimization_texture_frames,
            observed_frames=optimization_observed_frames,
            board_corners=board_corners,
            initial_corners=initial_corners,
            run_config=run_config,
            model_imaging=model_imaging_config,
        )
        optimized_homography = homography_from_corners(board_corners, optimized_corners)
        optimized_centers = warp_points(board_points, optimized_homography)
        summary = summarize_projection(
            optimized_corners,
            optimized_centers,
            truth_corners,
            truth_centers,
        )
        grid_validation = phase_grid_consistency_validation(
            observed_frames=observed_frames,
            board_points=board_points,
            board_corners=board_corners,
            image_corners=optimized_corners,
            run_config=run_config,
        )
        optimization = {
            **optimization,
            "geometry_gate": geometry_validation_gate(coarse_summary, summary),
            "grid_consistency_gate": grid_consistency_gate(
                coarse_grid_validation,
                grid_validation,
                run_config.grid_validation_max_image_rms_px,
            ),
        }
        payloads.append(
            {
                "model_phase_condition": model_imaging_config.phase_condition,
                "model_imaging_config": model_imaging_config,
                "optimized_corners": optimized_corners,
                "optimized_centers": optimized_centers,
                "summary": summary,
                "grid_validation": grid_validation,
                "optimization": optimization,
            }
        )
    return payloads


def photometric_optimization_frames(
    texture_frames: list[np.ndarray],
    observed_frames: list[np.ndarray],
    run_config: FullBoardRunConfig,
) -> tuple[list[np.ndarray], list[np.ndarray]]:
    indices = photometric_frame_indices(run_config.active_pattern, run_config.phase_steps)
    if indices is None:
        return texture_frames, observed_frames
    return [texture_frames[index] for index in indices], [observed_frames[index] for index in indices]


def photometric_frame_policy(run_config: FullBoardRunConfig) -> dict[str, Any]:
    return schema_photometric_frame_policy(run_config.active_pattern, run_config.phase_steps)


def format_defocus_candidate_results(
    candidate_payloads: list[dict[str, Any]],
    selected_payload: dict[str, Any],
) -> list[dict[str, Any]]:
    rows = []
    sorted_payloads = sorted(
        candidate_payloads,
        key=lambda item: item["optimization"]["final_residual_rms"],
    )
    for rank, payload in enumerate(sorted_payloads, start=1):
        model_condition = payload["model_phase_condition"]
        model_imaging = payload["model_imaging_config"]
        optimization = payload["optimization"]
        summary = payload["summary"]
        rows.append(
            {
                "rank_by_residual": rank,
                "selected": payload is selected_payload,
                "model_name": model_imaging.name,
                "model_defocus_radius_px": float(model_condition.defocus_radius_px),
                "model_psf": asdict(model_imaging.psf),
                "initial_residual_rms": float(optimization["initial_residual_rms"]),
                "final_residual_rms": float(optimization["final_residual_rms"]),
                "center_rms_px": float(summary["center_rms_px"]),
                "corner_rms_px": float(summary["corner_rms_px"]),
                "grid_validation_image_rms_px": payload["grid_validation"]["image_rms_px"],
                "grid_validation_board_rms_px": payload["grid_validation"]["board_rms_px"],
                "geometry_gate": optimization["geometry_gate"],
                "grid_consistency_gate": optimization["grid_consistency_gate"],
            }
        )
    return rows


def optimize_fullboard_homography(
    texture_frames: list[np.ndarray],
    observed_frames: list[np.ndarray],
    board_corners: np.ndarray,
    initial_corners: np.ndarray,
    run_config: FullBoardRunConfig,
    model_imaging: PredictionImagingConfig,
) -> tuple[np.ndarray, dict[str, Any]]:
    observed_linear = np.stack(
        [linearize_gray(frame, model_imaging.linearization_isp) for frame in observed_frames],
        axis=0,
    )
    full_residual = make_fullboard_residual(
        texture_frames=texture_frames,
        observed_linear=observed_linear,
        board_corners=board_corners,
        mask_corners=initial_corners,
        run_config=run_config,
        model_imaging=model_imaging,
    )
    before = full_residual(initial_corners)
    current_corners = initial_corners.copy()
    levels = []
    for scale in run_config.optimization_scales:
        level_inputs = make_scaled_level(
            texture_frames=texture_frames,
            observed_linear=observed_linear,
            board_corners=board_corners,
            current_corners=current_corners,
            run_config=run_config,
            model_imaging=model_imaging,
            scale=scale,
        )
        level_corners, level_result = optimize_fullboard_level(**level_inputs)
        current_corners = level_corners / scale
        levels.append(
            {
                **level_result,
                "scale": scale,
                "full_resolution_corner_update_rms_px": rms(
                    np.linalg.norm(current_corners - level_inputs["current_corners_unscaled"], axis=1)
                ),
            }
        )
    optimized = current_corners
    after = full_residual(optimized)
    return optimized, {
        "success": bool(all(level["success"] for level in levels)) if levels else True,
        "status": int(levels[-1]["status"]) if levels else 0,
        "message": str(levels[-1]["message"]) if levels else "no optimization levels",
        "nfev": int(sum(level["nfev"] for level in levels)),
        "nit": int(sum(level["nit"] for level in levels)),
        "levels": levels,
        "initial_residual_rms": float(np.sqrt(np.mean(before * before))),
        "final_residual_rms": float(np.sqrt(np.mean(after * after))),
    }


def make_scaled_level(
    texture_frames: list[np.ndarray],
    observed_linear: np.ndarray,
    board_corners: np.ndarray,
    current_corners: np.ndarray,
    run_config: FullBoardRunConfig,
    model_imaging: PredictionImagingConfig,
    scale: float,
) -> dict[str, Any]:
    level_width = max(8, int(round(run_config.width * scale)))
    level_height = max(8, int(round(run_config.height * scale)))
    level_stride = max(1, int(round(run_config.residual_stride * scale)))
    texture_size = (
        max(8, int(round(texture_frames[0].shape[1] * scale))),
        max(8, int(round(texture_frames[0].shape[0] * scale))),
    )
    interpolation = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
    level_textures = [cv2.resize(frame, texture_size, interpolation=interpolation) for frame in texture_frames]
    level_observed = np.stack(
        [
            cv2.resize(frame, (level_width, level_height), interpolation=interpolation)
            for frame in observed_linear
        ],
        axis=0,
    )
    level_config = replace(
        run_config,
        width=level_width,
        height=level_height,
        board_spacing_px=run_config.board_spacing_px * scale,
        board_margin_px=run_config.board_margin_px * scale,
        ring_pitch_px=run_config.ring_pitch_px * scale,
        residual_stride=level_stride,
    )
    level_imaging = scale_prediction_imaging_config(model_imaging, scale)
    return {
        "texture_frames": level_textures,
        "observed_linear": level_observed,
        "board_corners": board_corners * scale,
        "initial_corners": current_corners * scale,
        "current_corners_unscaled": current_corners,
        "run_config": level_config,
        "model_imaging": level_imaging,
    }


def optimize_fullboard_level(
    texture_frames: list[np.ndarray],
    observed_linear: np.ndarray,
    board_corners: np.ndarray,
    initial_corners: np.ndarray,
    current_corners_unscaled: np.ndarray,
    run_config: FullBoardRunConfig,
    model_imaging: PredictionImagingConfig,
) -> tuple[np.ndarray, dict[str, Any]]:
    del current_corners_unscaled
    residual_for_corners = make_fullboard_residual(
        texture_frames=texture_frames,
        observed_linear=observed_linear,
        board_corners=board_corners,
        mask_corners=initial_corners,
        run_config=run_config,
        model_imaging=model_imaging,
    )

    def objective(offsets: np.ndarray) -> float:
        residual = residual_for_corners(initial_corners + offsets.reshape(4, 2))
        return float(np.sqrt(np.mean(residual * residual)))

    before = residual_for_corners(initial_corners)
    result = minimize(
        objective,
        np.zeros(8, dtype=np.float64),
        method="Powell",
        options={
            "maxiter": 80,
            "xtol": 1e-3,
            "ftol": 1e-7,
            "disp": False,
        },
    )
    optimized = initial_corners + result.x.reshape(4, 2)
    after = residual_for_corners(optimized)
    return optimized, {
        "success": bool(result.success),
        "status": int(result.status),
        "message": str(result.message),
        "nfev": int(result.nfev),
        "nit": int(result.nit),
        "initial_residual_rms": float(np.sqrt(np.mean(before * before))),
        "final_residual_rms": float(np.sqrt(np.mean(after * after))),
    }


def make_fullboard_residual(
    texture_frames: list[np.ndarray],
    observed_linear: np.ndarray,
    board_corners: np.ndarray,
    mask_corners: np.ndarray,
    run_config: FullBoardRunConfig,
    model_imaging: PredictionImagingConfig,
):
    if run_config.active_pattern != "circular" and run_config.residual_mode != "intensity":
        raise ValueError("phase/hybrid residual modes are only defined for circular active_pattern.")
    mask_full = make_residual_mask(board_corners, mask_corners, run_config)
    stride = max(1, run_config.residual_stride)
    mask = mask_full[::stride, ::stride]
    observed_sample = observed_linear[:, ::stride, ::stride]
    observed_phase_residual_source = make_phase_residual_source(observed_sample, mask)

    def intensity_residual_for_prediction(predicted: np.ndarray) -> np.ndarray:
        values = []
        for obs_frame, pred_frame in zip(observed_sample, predicted):
            fit = affine_match(pred_frame[mask].reshape(-1), obs_frame[mask].reshape(-1))
            matched = fit[0] * pred_frame + fit[1]
            values.append((obs_frame[mask] - matched[mask]).reshape(-1))
        return np.concatenate(values)

    def residual_for_corners(corners: np.ndarray) -> np.ndarray:
        predicted = predict_fullboard_frames(
            texture_frames,
            board_corners,
            corners,
            run_config,
            model_imaging,
        )[:, ::stride, ::stride]
        intensity_residual = intensity_residual_for_prediction(predicted)
        phase_residual = phase_residual_for_prediction(
            predicted,
            observed_phase_residual_source,
            mask,
        )
        if run_config.residual_mode == "intensity":
            return intensity_residual
        if run_config.residual_mode == "phase":
            return run_config.phase_residual_weight * phase_residual
        if run_config.residual_mode == "hybrid":
            return np.concatenate([intensity_residual, run_config.phase_residual_weight * phase_residual])
        raise ValueError(run_config.residual_mode)

    return residual_for_corners


def make_phase_residual_source(frames: np.ndarray, mask: np.ndarray) -> dict[str, np.ndarray]:
    phasor = phase_phasor(frames)
    amplitude = np.abs(phasor)
    masked_amplitude = amplitude[mask]
    if masked_amplitude.size == 0:
        valid = mask.copy()
    else:
        threshold = float(np.percentile(masked_amplitude, 40))
        valid = mask & (amplitude >= threshold)
    unit = phasor / np.maximum(amplitude, 1e-9)
    weights = np.sqrt(np.clip(amplitude / max(float(np.max(masked_amplitude)) if masked_amplitude.size else 1.0, 1e-9), 0.0, 1.0))
    return {
        "unit": unit,
        "valid": valid,
        "weights": weights,
    }


def phase_residual_for_prediction(
    predicted_frames: np.ndarray,
    observed_source: dict[str, np.ndarray],
    mask: np.ndarray,
) -> np.ndarray:
    predicted_phasor = phase_phasor(predicted_frames)
    predicted_amplitude = np.abs(predicted_phasor)
    predicted_unit = predicted_phasor / np.maximum(predicted_amplitude, 1e-9)
    valid = observed_source["valid"] & mask
    if np.count_nonzero(valid) < 20:
        valid = mask
    weights = observed_source["weights"][valid]
    diff = (observed_source["unit"][valid] - predicted_unit[valid]) * weights
    return np.concatenate([diff.real, diff.imag])


def phase_phasor(frames: np.ndarray) -> np.ndarray:
    phases = np.asarray([2.0 * math.pi * index / frames.shape[0] for index in range(frames.shape[0])])
    return np.sum(frames * np.exp(-1j * phases)[:, None, None], axis=0)


def make_residual_mask(board_corners: np.ndarray, image_corners: np.ndarray, run_config: FullBoardRunConfig) -> np.ndarray:
    mask = np.zeros((run_config.height, run_config.width), dtype=np.uint8)
    polygon = np.round(image_corners).astype(np.int32)
    cv2.fillConvexPoly(mask, polygon, 255)
    kernel = np.ones((17, 17), dtype=np.uint8)
    mask = cv2.dilate(mask, kernel)
    return mask.astype(bool)


def predict_fullboard_frames(
    texture_frames: list[np.ndarray],
    board_corners: np.ndarray,
    image_corners: np.ndarray,
    run_config: FullBoardRunConfig,
    model_imaging: PredictionImagingConfig,
) -> np.ndarray:
    homography = homography_from_corners(board_corners, image_corners)
    frames = []
    for texture in texture_frames:
        warped = cv2.warpPerspective(
            texture,
            homography,
            (run_config.width, run_config.height),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0.52,
        )
        frames.append(apply_psf(np.clip(warped, 0.0, 1.0).astype(np.float32), model_imaging.psf))
    return np.stack(frames, axis=0).astype(np.float64)


def scale_prediction_imaging_config(model: PredictionImagingConfig, scale: float) -> PredictionImagingConfig:
    psf = model.psf
    scaled_psf = replace(
        psf,
        gaussian_sigma_px=psf.gaussian_sigma_px * scale,
        gaussian_sigma_y_px=None if psf.gaussian_sigma_y_px is None else psf.gaussian_sigma_y_px * scale,
        defocus_radius_px=psf.defocus_radius_px * scale,
        motion_blur_px=psf.motion_blur_px * scale,
    )
    scaled_condition = replace(
        model.phase_condition,
        defocus_radius_px=model.phase_condition.defocus_radius_px * scale,
        gaussian_sigma_px=model.phase_condition.gaussian_sigma_px * scale,
    )
    return replace(model, phase_condition=scaled_condition, psf=scaled_psf)


def summarize_projection(
    corners: np.ndarray,
    centers: np.ndarray,
    truth_corners: np.ndarray,
    truth_centers: np.ndarray,
) -> dict[str, Any]:
    center_errors = np.linalg.norm(centers - truth_centers, axis=1)
    corner_errors = np.linalg.norm(corners - truth_corners, axis=1)
    return {
        "center_rms_px": rms(center_errors),
        "center_p95_px": percentile(center_errors, 95),
        "center_max_px": float(np.max(center_errors)),
        "corner_rms_px": rms(corner_errors),
        "corner_max_px": float(np.max(corner_errors)),
        "corners": corners.tolist(),
    }


def geometry_validation_gate(coarse: dict[str, Any], optimized: dict[str, Any]) -> dict[str, Any]:
    center_ratio = safe_div(float(optimized["center_rms_px"]), float(coarse["center_rms_px"]))
    corner_ratio = safe_div(float(optimized["corner_rms_px"]), float(coarse["corner_rms_px"]))
    accepted = center_ratio < 0.95 and corner_ratio < 0.95
    return {
        "accepted": accepted,
        "center_rms_ratio": center_ratio,
        "corner_rms_ratio": corner_ratio,
        "reason": "improved_center_and_corner_geometry" if accepted else "geometry_regressed_or_not_improved_enough",
    }


def phase_grid_consistency_validation(
    observed_frames: list[np.ndarray],
    board_points: np.ndarray,
    board_corners: np.ndarray,
    image_corners: np.ndarray,
    run_config: FullBoardRunConfig,
) -> dict[str, Any]:
    homography = homography_from_corners(board_corners, image_corners)
    inverse_homography = np.linalg.inv(homography)
    board_width = int(math.ceil(float(np.max(board_corners[:, 0])))) + 1
    board_height = int(math.ceil(float(np.max(board_corners[:, 1])))) + 1
    warped_frames = [
        cv2.warpPerspective(
            frame,
            inverse_homography,
            (board_width, board_height),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=int(round(0.52 * 255.0)),
        )
        for frame in observed_frames
    ]
    patch_size = max(16, int(run_config.grid_validation_patch_px))
    half = patch_size / 2.0
    board_errors = []
    image_errors = []
    offsets = []
    failures = 0
    for center in board_points:
        x0 = int(round(float(center[0] - half)))
        y0 = int(round(float(center[1] - half)))
        x1 = x0 + patch_size
        y1 = y0 + patch_size
        if x0 < 0 or y0 < 0 or x1 > board_width or y1 > board_height:
            failures += 1
            continue
        patches = [frame[y0:y1, x0:x1] for frame in warped_frames]
        local_expected = center - np.asarray([x0, y0], dtype=np.float64)
        if run_config.active_pattern == "circular":
            local_estimate = estimate_phase_center(
                phase_frames=patches,
                initial_center=local_expected,
                pitch_px=run_config.ring_pitch_px,
            )
        elif run_config.active_pattern == "fringe_xy":
            local_estimate = estimate_fringe_xy_center(
                phase_frames=patches,
                initial_center=local_expected,
                pitch_px=run_config.ring_pitch_px,
                phase_steps=run_config.phase_steps,
            )
        elif run_config.active_pattern == "fringe_xy_multifrequency":
            lowfreq_frames, highfreq_frames = split_multifrequency_fringe_frames(patches, run_config.phase_steps)
            local_estimate = estimate_multifrequency_fringe_xy_center(
                highfreq_frames=highfreq_frames,
                lowfreq_frames=lowfreq_frames,
                initial_center=local_expected,
                high_pitch_px=run_config.ring_pitch_px,
                low_pitch_px=run_config.ring_pitch_px * run_config.lowfreq_multiplier,
                phase_steps=run_config.phase_steps,
            )
        else:
            raise ValueError(run_config.active_pattern)
        if local_estimate is None or not np.all(np.isfinite(local_estimate)):
            failures += 1
            continue
        estimated_board = np.asarray([x0, y0], dtype=np.float64) + local_estimate
        offset = estimated_board - center
        expected_image = warp_points(center.reshape(1, 2), homography)[0]
        estimated_image = warp_points(estimated_board.reshape(1, 2), homography)[0]
        board_errors.append(float(np.linalg.norm(offset)))
        image_errors.append(float(np.linalg.norm(estimated_image - expected_image)))
        offsets.append(offset)
    offset_array = np.asarray(offsets, dtype=np.float64) if offsets else np.zeros((0, 2), dtype=np.float64)
    return {
        "total_points": int(len(board_points)),
        "valid_points": int(len(board_errors)),
        "failures": int(failures),
        "failure_rate": safe_div(float(failures), float(len(board_points))),
        "patch_size_px": int(patch_size),
        "board_rms_px": rms(board_errors),
        "board_p95_px": percentile(board_errors, 95),
        "board_max_px": max(board_errors) if board_errors else None,
        "image_rms_px": rms(image_errors),
        "image_p95_px": percentile(image_errors, 95),
        "image_max_px": max(image_errors) if image_errors else None,
        "mean_offset_board_px": offset_array.mean(axis=0).tolist() if len(offset_array) else [None, None],
    }


def grid_consistency_gate(
    coarse: dict[str, Any],
    optimized: dict[str, Any],
    max_image_rms_px: float,
) -> dict[str, Any]:
    ratio = optional_ratio(optimized["image_rms_px"], coarse["image_rms_px"])
    min_valid = max(6, int(math.ceil(0.5 * float(optimized["total_points"]))))
    valid_enough = optimized["valid_points"] >= min_valid and optimized["failure_rate"] <= 0.35
    absolute_ok = bool(optimized["image_rms_px"] is not None and optimized["image_rms_px"] <= max_image_rms_px)
    accepted = bool(ratio is not None and ratio < 0.95 and valid_enough and absolute_ok)
    if accepted:
        reason = "improved_independent_phase_grid_consistency"
    elif not valid_enough:
        reason = "too_few_valid_phase_grid_checks"
    elif not absolute_ok:
        reason = "phase_grid_consistency_above_absolute_rms_gate"
    else:
        reason = "phase_grid_consistency_regressed_or_not_improved_enough"
    return {
        "accepted": accepted,
        "image_rms_ratio": ratio,
        "max_image_rms_px": float(max_image_rms_px),
        "absolute_ok": absolute_ok,
        "min_valid_points": min_valid,
        "valid_enough": valid_enough,
        "reason": reason,
    }


def optional_ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator <= 1e-12:
        return None
    return float(numerator / denominator)


def safe_div(numerator: float, denominator: float) -> float:
    if denominator == 0.0:
        return 0.0
    return float(numerator / denominator)


def write_debug_images(
    image_dir: Path,
    observed_frames: list[np.ndarray],
    texture_frames: list[np.ndarray],
    board_corners: np.ndarray,
    truth_corners: np.ndarray,
    coarse_corners: np.ndarray,
    optimized_corners: np.ndarray,
    run_config: FullBoardRunConfig,
    model_imaging: PredictionImagingConfig,
) -> None:
    for index, frame in enumerate(observed_frames):
        cv2.imwrite(str(image_dir / f"observed_phase_{index}.png"), frame)
    predicted = predict_fullboard_frames(
        texture_frames,
        board_corners,
        optimized_corners,
        run_config,
        model_imaging,
    )
    for index, frame in enumerate(predicted):
        cv2.imwrite(str(image_dir / f"predicted_phase_{index}.png"), np.clip(np.round(frame * 255.0), 0, 255).astype(np.uint8))
    annotation = cv2.cvtColor(observed_frames[0], cv2.COLOR_GRAY2BGR)
    draw_polygon(annotation, truth_corners, (0, 255, 0))
    draw_polygon(annotation, coarse_corners, (0, 0, 255))
    draw_polygon(annotation, optimized_corners, (255, 0, 0))
    cv2.imwrite(str(image_dir / "homography_overlay.png"), annotation)


def draw_polygon(image: np.ndarray, corners: np.ndarray, color: tuple[int, int, int]) -> None:
    points = np.round(corners).astype(np.int32).reshape(-1, 1, 2)
    cv2.polylines(image, [points], isClosed=True, color=color, thickness=2)


def write_summary(path: Path, result: dict[str, Any]) -> None:
    selection = result["optimization"].get("defocus_model_selection", {})
    lines = [
        "# Phase Full-Board Photometric Rehearsal",
        "",
        f"- status: {result['status']}",
        f"- image size: {result['run_config']['width']} x {result['run_config']['height']}",
        f"- grid: {result['run_config']['cols']} x {result['run_config']['rows']}",
        f"- active pattern: {result['run_config']['active_pattern']}",
        f"- observed imaging scenario: {result['observed_imaging']['name']}",
        f"- observed imaging notes: {result['observed_imaging']['notes']}",
        f"- screen refraction surrogate: {result['observed_imaging']['screen_refraction_px']:.3f} px",
        f"- selected model imaging: {result['prediction_imaging']['name']}",
        f"- selected model notes: {result['prediction_imaging']['notes']}",
        f"- observed defocus radius: {result['phase_condition']['defocus_radius_px']:.2f} px",
        f"- selected model defocus radius: {result['prediction_phase_condition']['defocus_radius_px']:.2f} px",
        f"- residual mode: {result['run_config']['residual_mode']}",
        f"- photometric frame policy: {result['optimization'].get('frame_policy', {}).get('photometric_residual_frames', 'all_frames')}",
        f"- optimization scales: {', '.join(str(scale) for scale in result['run_config']['optimization_scales'])}",
        f"- optimizer iterations/evals: {result['optimization']['nit']} / {result['optimization']['nfev']}",
        f"- photometric residual RMS: {result['optimization']['initial_residual_rms']:.6f} -> {result['optimization']['final_residual_rms']:.6f}",
        f"- geometry gate: {result['optimization']['geometry_gate']['accepted']} ({result['optimization']['geometry_gate']['reason']})",
        f"- grid consistency gate: {result['optimization']['grid_consistency_gate']['accepted']} ({result['optimization']['grid_consistency_gate']['reason']})",
        "",
        "| method | center RMS px | center p95 px | center max px | corner RMS px | corner max px |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, method in result["methods"].items():
        lines.append(
            "| "
            + " | ".join(
                [
                    name,
                    format_optional(method["center_rms_px"]),
                    format_optional(method["center_p95_px"]),
                    format_optional(method["center_max_px"]),
                    format_optional(method["corner_rms_px"]),
                    format_optional(method["corner_max_px"]),
                ]
            )
            + " |"
        )
    lines.append("")
    grid_validation = result["optimization"].get("grid_validation", {})
    if grid_validation:
        lines.extend(
            [
                "Independent phase grid consistency:",
                "",
                "| source | valid points | failures | board RMS px | board p95 px | image RMS px | image p95 px |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for name, metrics in grid_validation.items():
            lines.append(
                "| "
                + " | ".join(
                    [
                        name,
                        str(metrics["valid_points"]),
                        str(metrics["failures"]),
                        format_optional(metrics["board_rms_px"]),
                        format_optional(metrics["board_p95_px"]),
                        format_optional(metrics["image_rms_px"]),
                        format_optional(metrics["image_p95_px"]),
                    ]
                )
                + " |"
            )
        lines.append("")
    if selection.get("enabled"):
        lines.extend(
            [
                "PSF nuisance candidate scan:",
                "",
                "| rank | selected | model | model defocus px | residual RMS | geometry gate | grid gate | grid image RMS px | center RMS px | corner RMS px |",
                "|---:|---|---|---:|---:|---|---|---:|---:|---:|",
            ]
        )
        for candidate in selection.get("candidates", []):
            geometry_gate = candidate["geometry_gate"]
            grid_gate = candidate["grid_consistency_gate"]
            lines.append(
                "| "
                + " | ".join(
                    [
                        str(candidate["rank_by_residual"]),
                        "yes" if candidate["selected"] else "no",
                        candidate["model_name"],
                        f"{candidate['model_defocus_radius_px']:.2f}",
                        f"{candidate['final_residual_rms']:.6f}",
                        "accepted" if geometry_gate["accepted"] else "rejected",
                        "accepted" if grid_gate["accepted"] else "rejected",
                        format_optional(candidate["grid_validation_image_rms_px"]),
                        format_optional(candidate["center_rms_px"]),
                        format_optional(candidate["corner_rms_px"]),
                    ]
                )
                + " |"
            )
        lines.append("")
    lines.extend(
        [
            "Optimization levels:",
            "",
            "| scale | residual RMS before | residual RMS after | nfev | corner update RMS px |",
            "|---:|---:|---:|---:|---:|",
        ]
    )
    for level in result["optimization"].get("levels", []):
        lines.append(
            "| "
            + " | ".join(
                [
                    f"{level['scale']:.3f}",
                    f"{level['initial_residual_rms']:.6f}",
                    f"{level['final_residual_rms']:.6f}",
                    str(level["nfev"]),
                    format_optional(level["full_resolution_corner_update_rms_px"]),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append(
        "Interpretation: this is the first full-frame/whole-board photometric check; it optimizes a homography, not full camera intrinsics yet."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_sensitivity_summary(path: Path, results: list[dict[str, Any]]) -> None:
    lines = [
        "# Phase Full-Board Ring Pitch Sensitivity",
        "",
        "| pattern | observed imaging | model imaging | observed defocus px | model defocus px | ring pitch px | residual mode | geometry gate | grid gate | grid image RMS | coarse center RMS | fullboard center RMS | grid-gated center RMS | corner RMS | residual RMS |",
        "|---|---|---|---:|---:|---:|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for result in results:
        run_config = result["run_config"]
        condition = result["phase_condition"]
        prediction_condition = result.get("prediction_phase_condition", condition)
        coarse = result["methods"]["coarse_detector_points"]
        fullboard = result["methods"]["fullboard_photometric"]
        gated = result["methods"]["grid_consistency_gated_result"]
        geometry_gate = result["optimization"]["geometry_gate"]
        grid_gate = result["optimization"]["grid_consistency_gate"]
        grid_validation = result["optimization"]["grid_validation"]["fullboard_photometric"]
        lines.append(
            "| "
            + " | ".join(
                [
                    run_config["active_pattern"],
                    result.get("observed_imaging", {}).get("name", "simple"),
                    result.get("prediction_imaging", {}).get("name", "simple"),
                    f"{condition['defocus_radius_px']:.2f}",
                    f"{prediction_condition['defocus_radius_px']:.2f}",
                    f"{run_config['ring_pitch_px']:.2f}",
                    run_config["residual_mode"],
                    "accepted" if geometry_gate["accepted"] else "rejected",
                    "accepted" if grid_gate["accepted"] else "rejected",
                    format_optional(grid_validation["image_rms_px"]),
                    format_optional(coarse["center_rms_px"]),
                    format_optional(fullboard["center_rms_px"]),
                    format_optional(gated["center_rms_px"]),
                    format_optional(fullboard["corner_rms_px"]),
                    f"{result['optimization']['final_residual_rms']:.6f}",
                ]
            )
            + " |"
        )
    ready = [
        result
        for result in results
        if result["optimization"]["grid_consistency_gate"]["accepted"]
    ]
    if ready:
        best = min(ready, key=lambda item: item["methods"]["grid_consistency_gated_result"]["center_rms_px"])
        lines.extend(
            [
                "",
                "Best grid-accepted configuration:",
                "",
                f"- defocus radius: {best['phase_condition']['defocus_radius_px']:.2f} px",
                f"- model defocus radius: {best.get('prediction_phase_condition', best['phase_condition'])['defocus_radius_px']:.2f} px",
                f"- ring pitch: {best['run_config']['ring_pitch_px']:.2f} px",
                f"- grid-gated center RMS: {best['methods']['grid_consistency_gated_result']['center_rms_px']:.6f} px",
            ]
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: float | None) -> str:
    if value is None:
        return "nan"
    return f"{value:.6f}"


if __name__ == "__main__":
    raise SystemExit(main())
