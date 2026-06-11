#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.detection import phase_decode
from tennisbotcv.calibration.imaging import ISPConfig, PSFConfig, apply_imaging_chain_to_gray
from tennisbotcv.calibration.math_utils import percentile, rms
from tennisbotcv.calibration.optimization import (
    estimate_fringe_photometric_center,
    estimate_multifrequency_fringe_photometric_center,
    estimate_phase_photometric_center,
)
from tennisbotcv.calibration.targets import phase_render


def main() -> int:
    return run_phase_pattern_rehearsal(parse_args())


def run_phase_pattern_rehearsal(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    image_dir = output_dir / "images"
    if not args.no_images:
        image_dir.mkdir(parents=True, exist_ok=True)

    run_config = phase_render.PhaseRunConfig(
        patch_size_px=args.patch_size,
        repeats=args.repeats,
        disk_radius_px=args.disk_radius,
        ring_pitch_px=args.ring_pitch,
        lowfreq_multiplier=args.lowfreq_multiplier,
        edge_width_px=args.edge_width,
        center_jitter_px=args.center_jitter,
        phase_steps=args.phase_steps,
        seed=args.seed,
    )
    conditions = make_conditions(args)
    results = []
    for condition_index, condition in enumerate(conditions):
        print(
            f"[{condition_index + 1}/{len(conditions)}] defocus={condition.defocus_radius_px:.2f}px "
            f"gauss={condition.gaussian_sigma_px:.2f}px noise={condition.read_noise_e:.1f}e",
            flush=True,
        )
        condition_result = run_condition(
            run_config=run_config,
            condition=condition,
            output_dir=image_dir,
            condition_index=condition_index,
            write_images=not args.no_images,
        )
        results.append(condition_result)

    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready",
        "run_config": asdict(run_config),
        "conditions": results,
    }
    (output_dir / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    write_summary(output_dir / "summary.md", report)
    print(f"saved={output_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Compare ordinary disk center extraction with phase-shift circular, concentric, and "
            "orthogonal fringe active patterns under defocus and ISP-like degradation."
        )
    )
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_pattern_smoke")
    parser.add_argument("--patch-size", type=int, default=96)
    parser.add_argument("--repeats", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20260610)
    parser.add_argument("--disk-radius", type=float, default=15.0)
    parser.add_argument("--ring-pitch", type=float, default=10.0)
    parser.add_argument("--lowfreq-multiplier", type=float, default=2.0)
    parser.add_argument("--edge-width", type=float, default=0.8)
    parser.add_argument("--center-jitter", type=float, default=5.0)
    parser.add_argument("--phase-steps", type=int, default=4)
    parser.add_argument("--defocus-radii", default="0,1,2,4,6")
    parser.add_argument("--gaussian-sigma", type=float, default=0.2)
    parser.add_argument("--read-noise", type=float, default=0.8)
    parser.add_argument("--full-well", type=float, default=9000.0)
    parser.add_argument("--no-shot-noise", action="store_true")
    parser.add_argument("--bit-depth", type=int, default=10)
    parser.add_argument("--gamma", type=float, default=2.2)
    parser.add_argument("--exposure", type=float, default=0.9)
    parser.add_argument("--black-level", type=float, default=0.0)
    parser.add_argument("--no-images", action="store_true")
    return parser.parse_args()


def make_conditions(args: argparse.Namespace) -> list[phase_render.PhaseCondition]:
    radii = [float(item) for item in args.defocus_radii.split(",") if item.strip()]
    return [
        phase_render.PhaseCondition(
            defocus_radius_px=radius,
            gaussian_sigma_px=args.gaussian_sigma,
            read_noise_e=args.read_noise,
            full_well_e=args.full_well,
            bit_depth=args.bit_depth,
            gamma=args.gamma,
            black_level=args.black_level,
            exposure=args.exposure,
            shot_noise=not args.no_shot_noise,
        )
        for radius in radii
    ]


def run_condition(
    run_config: phase_render.PhaseRunConfig,
    condition: phase_render.PhaseCondition,
    output_dir: Path,
    condition_index: int,
    write_images: bool,
) -> dict[str, Any]:
    rng = np.random.default_rng(run_config.seed + 1009 * condition_index)
    method_errors: dict[str, list[float]] = {
        "disk_centroid": [],
        "disk_ellipse": [],
        "phase_circular_grating": [],
        "phase_concentric_lowfreq": [],
        "phase_concentric_multifrequency": [],
        "phase_fringe_xy": [],
        "phase_fringe_xy_lowfreq": [],
        "phase_fringe_xy_multifrequency": [],
        "phase_photometric_grating": [],
        "phase_photometric_fringe_xy": [],
        "phase_photometric_fringe_xy_multifrequency": [],
    }
    method_failures = {name: 0 for name in method_errors}
    samples: list[dict[str, Any]] = []
    for repeat in range(run_config.repeats):
        center = random_center(run_config, rng)
        disk_linear = phase_render.render_disk(run_config, center)
        disk_frame = degrade_to_gray(disk_linear, run_config, condition, rng)
        phase_linear = phase_render.render_phase_circular_grating(run_config, center)
        phase_frames = [degrade_to_gray(frame, run_config, condition, rng) for frame in phase_linear]
        lowfreq_pitch = run_config.ring_pitch_px * run_config.lowfreq_multiplier
        lowfreq_phase_linear = phase_render.render_phase_circular_grating(run_config, center, pitch_px=lowfreq_pitch)
        lowfreq_phase_frames = [
            degrade_to_gray(frame, run_config, condition, rng)
            for frame in lowfreq_phase_linear
        ]
        fringe_linear = phase_render.render_phase_fringe_xy(run_config, center)
        fringe_frames = [degrade_to_gray(frame, run_config, condition, rng) for frame in fringe_linear]
        lowfreq_fringe_linear = phase_render.render_phase_fringe_xy(run_config, center, pitch_px=lowfreq_pitch)
        lowfreq_fringe_frames = [
            degrade_to_gray(frame, run_config, condition, rng)
            for frame in lowfreq_fringe_linear
        ]

        estimates = {
            "disk_centroid": estimate_disk_centroid(disk_frame),
            "disk_ellipse": estimate_disk_ellipse(disk_frame),
            "phase_circular_grating": phase_decode.estimate_phase_center(
                phase_frames=phase_frames,
                initial_center=np.asarray([run_config.patch_size_px / 2.0, run_config.patch_size_px / 2.0]),
                pitch_px=run_config.ring_pitch_px,
            ),
            "phase_concentric_lowfreq": phase_decode.estimate_phase_center(
                phase_frames=lowfreq_phase_frames,
                initial_center=np.asarray([run_config.patch_size_px / 2.0, run_config.patch_size_px / 2.0]),
                pitch_px=lowfreq_pitch,
            ),
            "phase_concentric_multifrequency": phase_decode.estimate_multifrequency_concentric_center(
                highfreq_frames=phase_frames,
                lowfreq_frames=lowfreq_phase_frames,
                initial_center=np.asarray([run_config.patch_size_px / 2.0, run_config.patch_size_px / 2.0]),
                high_pitch_px=run_config.ring_pitch_px,
                low_pitch_px=lowfreq_pitch,
            ),
            "phase_fringe_xy": phase_decode.estimate_fringe_xy_center(
                phase_frames=fringe_frames,
                initial_center=np.asarray([run_config.patch_size_px / 2.0, run_config.patch_size_px / 2.0]),
                pitch_px=run_config.ring_pitch_px,
                phase_steps=run_config.phase_steps,
            ),
            "phase_fringe_xy_lowfreq": phase_decode.estimate_fringe_xy_center(
                phase_frames=lowfreq_fringe_frames,
                initial_center=np.asarray([run_config.patch_size_px / 2.0, run_config.patch_size_px / 2.0]),
                pitch_px=lowfreq_pitch,
                phase_steps=run_config.phase_steps,
            ),
            "phase_fringe_xy_multifrequency": phase_decode.estimate_multifrequency_fringe_xy_center(
                highfreq_frames=fringe_frames,
                lowfreq_frames=lowfreq_fringe_frames,
                initial_center=np.asarray([run_config.patch_size_px / 2.0, run_config.patch_size_px / 2.0]),
                high_pitch_px=run_config.ring_pitch_px,
                low_pitch_px=lowfreq_pitch,
                phase_steps=run_config.phase_steps,
            ),
            "phase_photometric_grating": estimate_phase_photometric_center(
                phase_frames=phase_frames,
                initial_center=np.asarray([run_config.patch_size_px / 2.0, run_config.patch_size_px / 2.0]),
                run_config=run_config,
                condition=condition,
            ),
            "phase_photometric_fringe_xy": estimate_fringe_photometric_center(
                phase_frames=fringe_frames,
                initial_center=np.asarray([run_config.patch_size_px / 2.0, run_config.patch_size_px / 2.0]),
                run_config=run_config,
                condition=condition,
            ),
            "phase_photometric_fringe_xy_multifrequency": estimate_multifrequency_fringe_photometric_center(
                highfreq_frames=fringe_frames,
                lowfreq_frames=lowfreq_fringe_frames,
                initial_center=np.asarray([run_config.patch_size_px / 2.0, run_config.patch_size_px / 2.0]),
                high_pitch_px=run_config.ring_pitch_px,
                low_pitch_px=lowfreq_pitch,
                phase_steps=run_config.phase_steps,
                run_config=run_config,
                condition=condition,
            ),
        }
        sample_row: dict[str, Any] = {
            "repeat": repeat,
            "truth": center.tolist(),
            "estimates": {},
            "errors_px": {},
        }
        for name, estimate in estimates.items():
            if estimate is None or not np.all(np.isfinite(estimate)):
                method_failures[name] += 1
                sample_row["estimates"][name] = None
                sample_row["errors_px"][name] = None
                continue
            error = float(np.linalg.norm(estimate - center))
            method_errors[name].append(error)
            sample_row["estimates"][name] = estimate.tolist()
            sample_row["errors_px"][name] = error
        samples.append(sample_row)

        if write_images and repeat == 0:
            stem = f"defocus_{condition.defocus_radius_px:.1f}".replace(".", "p")
            cv2.imwrite(str(output_dir / f"{stem}_disk.png"), disk_frame)
            for index, frame in enumerate(phase_frames):
                cv2.imwrite(str(output_dir / f"{stem}_phase_{index}.png"), frame)
            for index, frame in enumerate(fringe_frames):
                cv2.imwrite(str(output_dir / f"{stem}_fringe_{index}.png"), frame)
            for index, frame in enumerate(lowfreq_fringe_frames):
                cv2.imwrite(str(output_dir / f"{stem}_fringe_lowfreq_{index}.png"), frame)
            annotated = cv2.cvtColor(phase_frames[0], cv2.COLOR_GRAY2BGR)
            draw_marker(annotated, center, (0, 255, 0))
            phase_estimate = estimates["phase_circular_grating"]
            if phase_estimate is not None:
                draw_marker(annotated, phase_estimate, (0, 0, 255))
            cv2.imwrite(str(output_dir / f"{stem}_phase_annotation.png"), annotated)

    methods = {}
    for name, errors in method_errors.items():
        methods[name] = {
            "count": len(errors),
            "failures": method_failures[name],
            "failure_rate": safe_div(method_failures[name], run_config.repeats),
            "center_rms_px": rms(errors),
            "center_median_px": float(np.median(np.asarray(errors, dtype=np.float64))) if errors else None,
            "center_p95_px": percentile(errors, 95),
            "center_max_px": max(errors) if errors else None,
        }
    return {
        "condition": asdict(condition),
        "methods": methods,
        "samples": samples,
    }


def random_center(run_config: phase_render.PhaseRunConfig, rng: np.random.Generator) -> np.ndarray:
    half = run_config.patch_size_px / 2.0
    jitter = run_config.center_jitter_px
    return np.asarray(
        [
            half + float(rng.uniform(-jitter, jitter)),
            half + float(rng.uniform(-jitter, jitter)),
        ],
        dtype=np.float64,
    )


def degrade_to_gray(
    linear: np.ndarray,
    run_config: phase_render.PhaseRunConfig,
    condition: phase_render.PhaseCondition,
    rng: np.random.Generator,
) -> np.ndarray:
    _ = run_config
    return apply_imaging_chain_to_gray(
        linear,
        PSFConfig(
            defocus_radius_px=condition.defocus_radius_px,
            gaussian_sigma_px=condition.gaussian_sigma_px,
        ),
        ISPConfig(
        read_noise_e=condition.read_noise_e,
        full_well_e=condition.full_well_e,
        shot_noise=condition.shot_noise,
        bit_depth=condition.bit_depth,
        gamma=condition.gamma,
        exposure=condition.exposure,
        black_level=condition.black_level,
        ),
        rng,
    )


def estimate_disk_centroid(gray: np.ndarray) -> np.ndarray | None:
    image = gray.astype(np.float64)
    high = float(np.percentile(image, 90))
    weights = np.clip(high - image, 0.0, None)
    threshold = np.percentile(weights, 75)
    weights = np.where(weights >= threshold, weights, 0.0)
    total = float(np.sum(weights))
    if total <= 1e-9:
        return None
    yy, xx = np.mgrid[0 : gray.shape[0], 0 : gray.shape[1]].astype(np.float64)
    return np.asarray([np.sum(xx * weights) / total, np.sum(yy * weights) / total], dtype=np.float64)


def estimate_disk_ellipse(gray: np.ndarray) -> np.ndarray | None:
    blurred = cv2.GaussianBlur(gray, (0, 0), 0.5)
    _, binary = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None
    center = np.asarray([(gray.shape[1] - 1.0) / 2.0, (gray.shape[0] - 1.0) / 2.0], dtype=np.float64)
    contour = min(contours, key=lambda item: contour_center_distance(item, center))
    if len(contour) < 5 or cv2.contourArea(contour) < 10.0:
        return None
    ellipse = cv2.fitEllipse(contour)
    return np.asarray(ellipse[0], dtype=np.float64)


def contour_center_distance(contour: np.ndarray, center: np.ndarray) -> float:
    moments = cv2.moments(contour)
    if abs(moments["m00"]) <= 1e-9:
        points = contour.reshape(-1, 2)
        centroid = np.mean(points, axis=0)
    else:
        centroid = np.asarray([moments["m10"] / moments["m00"], moments["m01"] / moments["m00"]], dtype=np.float64)
    return float(np.linalg.norm(centroid - center))


def draw_marker(image: np.ndarray, point: np.ndarray, color: tuple[int, int, int]) -> None:
    cv2.drawMarker(
        image,
        (int(round(point[0])), int(round(point[1]))),
        color,
        markerType=cv2.MARKER_CROSS,
        markerSize=12,
        thickness=1,
    )


def safe_div(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return float(numerator / denominator)


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Phase Pattern Rehearsal",
        "",
        f"- status: {report['status']}",
        f"- repeats per condition: {report['run_config']['repeats']}",
        f"- patch size: {report['run_config']['patch_size_px']} px",
        "",
        "| defocus radius px | method | center RMS px | median px | p95 px | max px | failures |",
        "|---:|---|---:|---:|---:|---:|---:|",
    ]
    for condition in report["conditions"]:
        defocus = condition["condition"]["defocus_radius_px"]
        for name, metrics in condition["methods"].items():
            lines.append(
                "| "
                + " | ".join(
                    [
                        f"{defocus:.2f}",
                        name,
                        format_optional(metrics["center_rms_px"]),
                        format_optional(metrics["center_median_px"]),
                        format_optional(metrics["center_p95_px"]),
                        format_optional(metrics["center_max_px"]),
                        str(metrics["failures"]),
                    ]
                )
                + " |"
            )
    lines.append("")
    lines.append(
        "Interpretation: this is a local ROI active-pattern benchmark for the future target-reprojection loop, not a full camera calibration."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: float | None) -> str:
    if value is None:
        return "nan"
    return f"{value:.6f}"


if __name__ == "__main__":
    raise SystemExit(main())
