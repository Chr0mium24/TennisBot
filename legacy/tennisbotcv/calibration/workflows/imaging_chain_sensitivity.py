#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np


from tennisbotcv.calibration.detection import estimate_fringe_xy_center, estimate_phase_center
from tennisbotcv.calibration.imaging import ISPConfig, PSFConfig, apply_imaging_chain_to_gray
from tennisbotcv.calibration.optimization import estimate_fringe_photometric_center
from tennisbotcv.calibration.targets.phase_render import (
    PhaseCondition,
    PhaseRunConfig,
    render_phase_circular_grating,
    render_phase_fringe_xy,
)


METHOD_NAMES = (
    "phase_circular_grating",
    "phase_fringe_xy",
    "phase_photometric_fringe_xy",
)


@dataclass(frozen=True)
class ImagingScenario:
    name: str
    observed_psf: PSFConfig
    observed_isp: ISPConfig
    prediction_condition: PhaseCondition
    notes: str


def main() -> int:
    return run_imaging_chain_sensitivity(parse_args())


def run_imaging_chain_sensitivity(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    if not args.no_images:
        (output_dir / "images").mkdir(parents=True, exist_ok=True)
    result = run_sensitivity(args, output_dir)
    (output_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    write_summary(output_dir / "summary.md", result)
    print(f"saved={output_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Stress active phase-pattern localization with a richer PSF/ISP forward model. "
            "The observation side can use elliptic defocus, motion blur, denoise, sharpen, row noise, "
            "PRNU/DSNU, Bayer demosaic, gamma, and quantization while the photometric predictor stays simpler."
        )
    )
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/imaging_chain_sensitivity")
    parser.add_argument("--patch-size", type=int, default=96)
    parser.add_argument("--repeats", type=int, default=24)
    parser.add_argument("--seed", type=int, default=20260610)
    parser.add_argument("--ring-pitch", type=float, default=20.0)
    parser.add_argument("--center-jitter", type=float, default=5.0)
    parser.add_argument("--phase-steps", type=int, default=4)
    parser.add_argument("--read-noise", type=float, default=0.2)
    parser.add_argument("--full-well", type=float, default=9000.0)
    parser.add_argument("--no-shot-noise", action="store_true")
    parser.add_argument("--bit-depth", type=int, default=10)
    parser.add_argument("--gamma", type=float, default=2.2)
    parser.add_argument("--exposure", type=float, default=0.9)
    parser.add_argument("--black-level", type=float, default=0.0)
    parser.add_argument("--scenario", default="all")
    parser.add_argument("--no-images", action="store_true")
    return parser.parse_args()


def run_sensitivity(args: argparse.Namespace, output_dir: Path) -> dict[str, Any]:
    run_config = PhaseRunConfig(
        patch_size_px=args.patch_size,
        repeats=args.repeats,
        disk_radius_px=15.0,
        ring_pitch_px=args.ring_pitch,
        lowfreq_multiplier=2.0,
        edge_width_px=0.8,
        center_jitter_px=args.center_jitter,
        phase_steps=args.phase_steps,
        seed=args.seed,
    )
    scenarios = make_scenarios(args)
    if args.scenario != "all":
        scenarios = [scenario for scenario in scenarios if scenario.name == args.scenario]
        if not scenarios:
            raise ValueError(f"Unknown scenario: {args.scenario}")
    scenario_results = []
    for scenario_index, scenario in enumerate(scenarios):
        print(f"[{scenario_index + 1}/{len(scenarios)}] scenario={scenario.name}", flush=True)
        scenario_results.append(
            run_scenario(
                scenario=scenario,
                run_config=run_config,
                scenario_index=scenario_index,
                seed=args.seed,
                output_dir=output_dir,
                write_images=not args.no_images,
            )
        )
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready",
        "run_config": asdict(run_config),
        "scenarios": scenario_results,
    }


def make_scenarios(args: argparse.Namespace) -> list[ImagingScenario]:
    shot_noise = not args.no_shot_noise
    base_isp = ISPConfig(
        read_noise_e=args.read_noise,
        full_well_e=args.full_well,
        shot_noise=shot_noise,
        bit_depth=args.bit_depth,
        gamma=args.gamma,
        exposure=args.exposure,
        black_level=args.black_level,
    )

    def prediction(defocus: float, gaussian: float, isp: ISPConfig | None = None) -> PhaseCondition:
        model_isp = base_isp if isp is None else isp
        return PhaseCondition(
            defocus_radius_px=defocus,
            gaussian_sigma_px=gaussian,
            read_noise_e=model_isp.read_noise_e,
            full_well_e=model_isp.full_well_e,
            bit_depth=model_isp.bit_depth,
            gamma=model_isp.gamma,
            black_level=model_isp.black_level,
            exposure=model_isp.exposure,
            shot_noise=False,
        )

    sharpen_isp = replace(base_isp, denoise_sigma_px=0.7, sharpen_amount=0.7, sharpen_sigma_px=1.1, row_noise_e=0.8, prnu_sigma=0.006)
    low_light_isp = replace(base_isp, full_well_e=2500.0, read_noise_e=4.5, row_noise_e=1.0, dsnu_e=0.8, shot_noise=shot_noise)
    gamma_actual_isp = replace(base_isp, gamma=1.8, black_level=0.02)
    gamma_model_isp = replace(base_isp, gamma=2.2, black_level=0.0)
    return [
        ImagingScenario(
            name="matched_defocus2",
            observed_psf=PSFConfig(defocus_radius_px=2.0, gaussian_sigma_px=0.2),
            observed_isp=base_isp,
            prediction_condition=prediction(2.0, 0.2),
            notes="Observation and prediction use the same simple disk defocus model.",
        ),
        ImagingScenario(
            name="matched_defocus5",
            observed_psf=PSFConfig(defocus_radius_px=5.0, gaussian_sigma_px=0.2),
            observed_isp=base_isp,
            prediction_condition=prediction(5.0, 0.2),
            notes="Strong but model-matched circular defocus.",
        ),
        ImagingScenario(
            name="elliptic_defocus5",
            observed_psf=PSFConfig(defocus_radius_px=5.0, defocus_ellipticity=0.62, defocus_angle_deg=28.0, gaussian_sigma_px=0.2),
            observed_isp=base_isp,
            prediction_condition=prediction(5.0, 0.2),
            notes="Astigmatic/elliptic defocus observed, circular defocus predicted.",
        ),
        ImagingScenario(
            name="motion_plus_defocus",
            observed_psf=PSFConfig(defocus_radius_px=3.0, gaussian_sigma_px=0.15, motion_blur_px=5.0, motion_angle_deg=22.0),
            observed_isp=base_isp,
            prediction_condition=prediction(3.0, 0.15),
            notes="Short motion smear is present in observation but missing from the predictor.",
        ),
        ImagingScenario(
            name="isp_sharpen_denoise",
            observed_psf=PSFConfig(defocus_radius_px=5.0, gaussian_sigma_px=0.2),
            observed_isp=sharpen_isp,
            prediction_condition=prediction(5.0, 0.2, base_isp),
            notes="Denoise, unsharp masking, row noise, and PRNU are present in observation.",
        ),
        ImagingScenario(
            name="low_light_noisy",
            observed_psf=PSFConfig(defocus_radius_px=5.0, gaussian_sigma_px=0.2),
            observed_isp=low_light_isp,
            prediction_condition=prediction(5.0, 0.2, low_light_isp),
            notes="Low full-well, read noise, row noise, DSNU, and optional shot noise.",
        ),
        ImagingScenario(
            name="gamma_blacklevel_mismatch",
            observed_psf=PSFConfig(defocus_radius_px=5.0, gaussian_sigma_px=0.2),
            observed_isp=gamma_actual_isp,
            prediction_condition=prediction(5.0, 0.2, gamma_model_isp),
            notes="Observed gamma/black level differ from the photometric model.",
        ),
    ]


def random_center(run_config: PhaseRunConfig, rng: np.random.Generator) -> np.ndarray:
    half = run_config.patch_size_px / 2.0
    jitter = run_config.center_jitter_px
    return np.asarray(
        [
            half + float(rng.uniform(-jitter, jitter)),
            half + float(rng.uniform(-jitter, jitter)),
        ],
        dtype=np.float64,
    )


def run_scenario(
    scenario: ImagingScenario,
    run_config: PhaseRunConfig,
    scenario_index: int,
    seed: int,
    output_dir: Path,
    write_images: bool,
) -> dict[str, Any]:
    rng = np.random.default_rng(seed + 7919 * scenario_index)
    errors: dict[str, list[float]] = {name: [] for name in METHOD_NAMES}
    vectors: dict[str, list[list[float]]] = {name: [] for name in METHOD_NAMES}
    failures = {name: 0 for name in METHOD_NAMES}
    initial_center = np.asarray([run_config.patch_size_px / 2.0, run_config.patch_size_px / 2.0], dtype=np.float64)
    sample_payloads = []
    for repeat in range(run_config.repeats):
        center = random_center(run_config, rng)
        circular_frames = [
            apply_imaging_chain_to_gray(frame, scenario.observed_psf, scenario.observed_isp, rng)
            for frame in render_phase_circular_grating(run_config, center)
        ]
        fringe_frames = [
            apply_imaging_chain_to_gray(frame, scenario.observed_psf, scenario.observed_isp, rng)
            for frame in render_phase_fringe_xy(run_config, center)
        ]
        estimates = {
            "phase_circular_grating": estimate_phase_center(
                phase_frames=circular_frames,
                initial_center=initial_center,
                pitch_px=run_config.ring_pitch_px,
            ),
            "phase_fringe_xy": estimate_fringe_xy_center(
                phase_frames=fringe_frames,
                initial_center=initial_center,
                pitch_px=run_config.ring_pitch_px,
                phase_steps=run_config.phase_steps,
            ),
            "phase_photometric_fringe_xy": estimate_fringe_photometric_center(
                phase_frames=fringe_frames,
                initial_center=initial_center,
                run_config=run_config,
                condition=scenario.prediction_condition,
            ),
        }
        for name, estimate in estimates.items():
            if estimate is None or np.any(~np.isfinite(estimate)):
                failures[name] += 1
                continue
            vector = np.asarray(estimate, dtype=np.float64) - center
            vectors[name].append(vector.tolist())
            errors[name].append(float(np.linalg.norm(vector)))
        if repeat < 2:
            sample_payloads.append(format_sample(center, estimates))
            if write_images:
                write_sample_images(output_dir / "images", scenario.name, repeat, circular_frames, fringe_frames)
    methods = {
        name: summarize_method(errors[name], vectors[name], failures[name])
        for name in METHOD_NAMES
    }
    return {
        "scenario": {
            "name": scenario.name,
            "observed_psf": asdict(scenario.observed_psf),
            "observed_isp": asdict(scenario.observed_isp),
            "prediction_condition": asdict(scenario.prediction_condition),
            "notes": scenario.notes,
        },
        "methods": methods,
        "samples": sample_payloads,
    }


def summarize_method(errors: list[float], vectors: list[list[float]], failures: int) -> dict[str, Any]:
    if not errors:
        return {
            "center_rms_px": None,
            "center_median_px": None,
            "center_p95_px": None,
            "center_max_px": None,
            "mean_dx_px": None,
            "mean_dy_px": None,
            "bias_norm_px": None,
            "failures": failures,
            "successes": 0,
        }
    error_array = np.asarray(errors, dtype=np.float64)
    vector_array = np.asarray(vectors, dtype=np.float64)
    mean_vector = np.mean(vector_array, axis=0)
    return {
        "center_rms_px": float(np.sqrt(np.mean(error_array * error_array))),
        "center_median_px": float(np.median(error_array)),
        "center_p95_px": float(np.percentile(error_array, 95)),
        "center_max_px": float(np.max(error_array)),
        "mean_dx_px": float(mean_vector[0]),
        "mean_dy_px": float(mean_vector[1]),
        "bias_norm_px": float(np.linalg.norm(mean_vector)),
        "failures": failures,
        "successes": len(errors),
    }


def format_sample(center: np.ndarray, estimates: dict[str, np.ndarray | None]) -> dict[str, Any]:
    return {
        "truth_center": center.tolist(),
        "estimates": {
            name: None if estimate is None else np.asarray(estimate, dtype=np.float64).tolist()
            for name, estimate in estimates.items()
        },
    }


def write_sample_images(
    image_dir: Path,
    scenario_name: str,
    repeat: int,
    circular_frames: list[np.ndarray],
    fringe_frames: list[np.ndarray],
) -> None:
    image_dir.mkdir(parents=True, exist_ok=True)
    circular = np.concatenate(circular_frames, axis=1)
    fringe = np.concatenate(fringe_frames, axis=1)
    cv2.imwrite(str(image_dir / f"{scenario_name}_{repeat:02d}_circular.png"), circular)
    cv2.imwrite(str(image_dir / f"{scenario_name}_{repeat:02d}_fringe.png"), fringe)


def write_summary(path: Path, result: dict[str, Any]) -> None:
    lines = [
        "# Imaging Chain Sensitivity",
        "",
        f"- status: {result['status']}",
        f"- repeats per scenario: {result['run_config']['repeats']}",
        f"- patch size: {result['run_config']['patch_size_px']} px",
        f"- ring pitch: {result['run_config']['ring_pitch_px']} px",
        "",
        "| scenario | method | RMS px | bias px | p95 px | max px | failures | notes |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for scenario in result["scenarios"]:
        notes = scenario["scenario"]["notes"]
        for name, metrics in scenario["methods"].items():
            lines.append(
                "| "
                + " | ".join(
                    [
                        scenario["scenario"]["name"],
                        name,
                        format_optional(metrics["center_rms_px"]),
                        format_optional(metrics["bias_norm_px"]),
                        format_optional(metrics["center_p95_px"]),
                        format_optional(metrics["center_max_px"]),
                        str(metrics["failures"]),
                        notes,
                    ]
                )
                + " |"
            )
    lines.extend(
        [
            "",
            "Interpretation: this isolates PSF/ISP mismatch at the local active-pattern level. "
            "Low RMS with matched defocus does not guarantee robustness when the observed optical/ISP chain "
            "contains anisotropy, motion, sharpening, denoise, row noise, or gamma/black-level mismatch.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: float | None) -> str:
    if value is None:
        return "nan"
    return f"{value:.6f}"


if __name__ == "__main__":
    raise SystemExit(main())
