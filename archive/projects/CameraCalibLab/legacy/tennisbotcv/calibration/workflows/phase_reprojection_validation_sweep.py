#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import numpy as np

from tennisbotcv.calibration.targets.phase_render import PhaseCondition, PhaseRunConfig
from tennisbotcv.calibration.workflows.phase_grid_reprojection_rehearsal import ReprojectionRunConfig, run_rehearsal


METHODS_TO_TRACK = (
    "coarse_observation",
    "phase_fringe_reprojection",
    "phase_photometric_fringe_reprojection",
    "phase_photometric_fringe_candidate_reprojection",
)


def main() -> int:
    return run_phase_reprojection_validation_sweep(parse_args())


def run_phase_reprojection_validation_sweep(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    report = run_sweep(args)
    (output_dir / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    write_summary(output_dir / "summary.md", report)
    print(f"saved={output_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run a compact multi-seed validation sweep for phase-grid target-reprojection candidate models."
        )
    )
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_reprojection_validation_sweep")
    parser.add_argument("--profile", choices=["wide", "tele"], default="wide")
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--height", type=int, default=540)
    parser.add_argument("--cols", type=int, default=6)
    parser.add_argument("--rows", type=int, default=4)
    parser.add_argument("--spacing", type=float, default=0.052)
    parser.add_argument("--margin", type=float, default=0.04)
    parser.add_argument("--num-views", type=int, default=6)
    parser.add_argument("--seed", type=int, default=20260610)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--seed-step", type=int, default=1009)
    parser.add_argument("--scenarios", default="elliptic_defocus,motion_plus_defocus")
    parser.add_argument("--validation-views", type=int, default=0)
    parser.add_argument("--cross-validation-folds", type=int, default=3)
    parser.add_argument("--coarse-noise", type=float, default=0.08)
    parser.add_argument("--coarse-radial-bias", type=float, default=0.08)
    parser.add_argument("--refine-rounds", type=int, default=1)
    parser.add_argument("--patch-size", type=int, default=96)
    parser.add_argument("--disk-radius", type=float, default=15.0)
    parser.add_argument("--ring-pitch", type=float, default=20.0)
    parser.add_argument("--lowfreq-multiplier", type=float, default=2.0)
    parser.add_argument("--edge-width", type=float, default=0.8)
    parser.add_argument("--phase-steps", type=int, default=4)
    parser.add_argument("--defocus-radius", type=float, default=5.0)
    parser.add_argument("--gaussian-sigma", type=float, default=0.2)
    parser.add_argument("--read-noise", type=float, default=0.2)
    parser.add_argument("--full-well", type=float, default=9000.0)
    parser.add_argument("--bit-depth", type=int, default=10)
    parser.add_argument("--gamma", type=float, default=2.2)
    parser.add_argument("--exposure", type=float, default=0.9)
    parser.add_argument("--black-level", type=float, default=0.0)
    parser.add_argument("--no-shot-noise", action="store_true")
    parser.add_argument("--observed-motion-blur", type=float, default=5.0)
    parser.add_argument("--observed-motion-angle", type=float, default=22.0)
    parser.add_argument(
        "--motion-candidate-blurs",
        default="",
        help="Comma-separated motion blur lengths for motion candidate scans. Empty uses observed motion blur.",
    )
    parser.add_argument(
        "--motion-candidate-angles",
        default="",
        help="Comma-separated motion blur angles for motion candidate scans. Empty uses observed motion angle.",
    )
    parser.add_argument("--max-calib-rms-ratio", type=float, default=0.90)
    parser.add_argument("--max-fx-std-ratio", type=float, default=0.90)
    parser.add_argument("--max-cv-reprojection-ratio", type=float, default=0.90)
    parser.add_argument("--max-cv-solvepnp-failures", type=int, default=0)
    parser.add_argument("--min-expected-candidate-fraction", type=float, default=0.80)
    return parser.parse_args()


def run_sweep(args: argparse.Namespace) -> dict[str, Any]:
    scenarios = [item.strip() for item in args.scenarios.split(",") if item.strip()]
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
    rows = []
    for scenario in scenarios:
        candidate_spec = candidate_spec_for_scenario(
            scenario,
            args.defocus_radius,
            observed_motion_blur=args.observed_motion_blur,
            observed_motion_angle=args.observed_motion_angle,
            motion_candidate_blurs=parse_float_list(args.motion_candidate_blurs, args.observed_motion_blur),
            motion_candidate_angles=parse_float_list(args.motion_candidate_angles, args.observed_motion_angle),
        )
        for repeat in range(args.repeats):
            seed = int(args.seed + repeat * args.seed_step)
            print(f"scenario={scenario} repeat={repeat} seed={seed}", flush=True)
            run_config = ReprojectionRunConfig(
                profile=args.profile,
                width=args.width,
                height=args.height,
                cols=args.cols,
                rows=args.rows,
                spacing_m=args.spacing,
                margin_m=args.margin,
                num_views=args.num_views,
                seed=seed,
                coarse_noise_px=args.coarse_noise,
                coarse_radial_bias_px=args.coarse_radial_bias,
                patch_size_px=args.patch_size,
                ring_pitch_px=args.ring_pitch,
                lowfreq_multiplier=args.lowfreq_multiplier,
                phase_steps=args.phase_steps,
                refine_rounds=args.refine_rounds,
                validation_views=args.validation_views,
                cross_validation_folds=args.cross_validation_folds,
                observed_imaging_scenario=scenario,
                observed_motion_blur_px=args.observed_motion_blur,
                observed_motion_angle_deg=args.observed_motion_angle,
                fit_imaging_candidates=tuple(candidate_spec.split(",")),
            )
            result = run_rehearsal(run_config, phase_config, phase_condition)
            rows.extend(extract_rows(result, scenario, repeat, seed, candidate_spec))
    summary = summarize_rows(rows)
    acceptance = acceptance_summary(
        rows=rows,
        scenarios=scenarios,
        defocus_radius=args.defocus_radius,
        observed_motion_blur=args.observed_motion_blur,
        observed_motion_angle=args.observed_motion_angle,
        max_calib_rms_ratio=args.max_calib_rms_ratio,
        max_fx_std_ratio=args.max_fx_std_ratio,
        max_cv_reprojection_ratio=args.max_cv_reprojection_ratio,
        max_cv_solvepnp_failures=args.max_cv_solvepnp_failures,
        min_expected_candidate_fraction=args.min_expected_candidate_fraction,
        cross_validation_folds=args.cross_validation_folds,
    )
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready" if acceptance["accepted"] else "partial",
        "run_config": {
            "profile": args.profile,
            "width": args.width,
            "height": args.height,
            "num_views": args.num_views,
            "repeats": args.repeats,
            "scenarios": scenarios,
            "validation_views": args.validation_views,
            "cross_validation_folds": args.cross_validation_folds,
            "defocus_radius_px": args.defocus_radius,
            "ring_pitch_px": args.ring_pitch,
            "shot_noise": not args.no_shot_noise,
            "observed_motion_blur_px": args.observed_motion_blur,
            "observed_motion_angle_deg": args.observed_motion_angle,
            "motion_candidate_blurs": parse_float_list(args.motion_candidate_blurs, args.observed_motion_blur),
            "motion_candidate_angles": parse_float_list(args.motion_candidate_angles, args.observed_motion_angle),
        },
        "phase_condition": asdict(phase_condition),
        "rows": rows,
        "summary": summary,
        "acceptance": acceptance,
    }


def candidate_spec_for_scenario(
    scenario: str,
    defocus_radius: float,
    observed_motion_blur: float,
    observed_motion_angle: float,
    motion_candidate_blurs: list[float],
    motion_candidate_angles: list[float],
) -> str:
    if scenario == "elliptic_defocus":
        return f"simple:{defocus_radius - 1:g},simple:{defocus_radius:g},elliptic:{defocus_radius:g}"
    if scenario == "motion_plus_defocus":
        candidates = [f"simple:{defocus_radius:g}"]
        motion_specs = [
            f"motion:{defocus_radius:g}:{blur:g}:{angle:g}"
            for blur in motion_candidate_blurs
            for angle in motion_candidate_angles
        ]
        observed_spec = f"motion:{defocus_radius:g}:{observed_motion_blur:g}:{observed_motion_angle:g}"
        if observed_spec not in motion_specs:
            motion_specs.append(observed_spec)
        return ",".join(candidates + motion_specs)
    if scenario == "gamma_blacklevel_mismatch":
        return f"simple:{defocus_radius:g},gamma_blacklevel:{defocus_radius:g}"
    return f"simple:{defocus_radius:g}"


def extract_rows(
    result: dict[str, Any],
    scenario: str,
    repeat: int,
    seed: int,
    candidate_spec: str,
) -> list[dict[str, Any]]:
    selected_counts = {}
    rounds = result.get("refinement", {}).get("rounds", [])
    if rounds:
        selected_counts = rounds[-1].get("phase_photometric_fringe_candidate_reprojection", {}).get("selected_candidate_counts", {})
    rows = []
    for method in METHODS_TO_TRACK:
        method_result = result["methods"][method]
        calibration = method_result["calibration"]
        row = {
            "scenario": scenario,
            "repeat": repeat,
            "seed": seed,
            "method": method,
            "candidate_spec": candidate_spec,
            "selected_counts": selected_counts if method == "phase_photometric_fringe_candidate_reprojection" else None,
            "center_rms_px": method_result.get("center_truth_rms_px"),
            "calib_rms_px": calibration.get("rms_px"),
            "fx_std_px": calibration.get("opencv_std_intrinsics", {}).get("fx"),
            "fx_error_pct": 100.0 * calibration.get("fx_rel_error", 0.0),
            "cv_reprojection_rms_px": method_result.get("cross_validation", {}).get("reprojection_rms_px"),
            "cv_truth_projection_rms_px": method_result.get("cross_validation", {}).get("truth_projection_rms_px"),
            "cv_solvepnp_failures": method_result.get("cross_validation", {}).get("solvepnp_failures"),
        }
        rows.append(row)
    return rows


def summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    keys = sorted({(row["scenario"], row["method"]) for row in rows})
    for scenario, method in keys:
        group = [row for row in rows if row["scenario"] == scenario and row["method"] == method]
        summary[f"{scenario}/{method}"] = {
            "runs": len(group),
            "center_rms_median_px": median(row.get("center_rms_px") for row in group),
            "calib_rms_median_px": median(row.get("calib_rms_px") for row in group),
            "fx_std_median_px": median(row.get("fx_std_px") for row in group),
            "cv_reprojection_rms_median_px": median(row.get("cv_reprojection_rms_px") for row in group),
            "cv_truth_projection_rms_median_px": median(row.get("cv_truth_projection_rms_px") for row in group),
            "selected_counts": merge_counts(row.get("selected_counts") for row in group),
        }
    summary["candidate_vs_baseline"] = compare_candidate_vs_baseline(rows)
    return summary


def compare_candidate_vs_baseline(rows: list[dict[str, Any]]) -> dict[str, Any]:
    comparisons = {}
    for scenario in sorted({row["scenario"] for row in rows}):
        candidate = [
            row
            for row in rows
            if row["scenario"] == scenario and row["method"] == "phase_photometric_fringe_candidate_reprojection"
        ]
        baseline = [
            row
            for row in rows
            if row["scenario"] == scenario and row["method"] == "phase_photometric_fringe_reprojection"
        ]
        comparisons[scenario] = {
            "candidate_runs": len(candidate),
            "baseline_runs": len(baseline),
            "calib_rms_ratio_median": safe_ratio(
                median(row.get("calib_rms_px") for row in candidate),
                median(row.get("calib_rms_px") for row in baseline),
            ),
            "fx_std_ratio_median": safe_ratio(
                median(row.get("fx_std_px") for row in candidate),
                median(row.get("fx_std_px") for row in baseline),
            ),
            "cv_reprojection_ratio_median": safe_ratio(
                median(row.get("cv_reprojection_rms_px") for row in candidate),
                median(row.get("cv_reprojection_rms_px") for row in baseline),
            ),
        }
    return comparisons


def acceptance_summary(
    rows: list[dict[str, Any]],
    scenarios: list[str],
    defocus_radius: float,
    observed_motion_blur: float,
    observed_motion_angle: float,
    max_calib_rms_ratio: float,
    max_fx_std_ratio: float,
    max_cv_reprojection_ratio: float,
    max_cv_solvepnp_failures: int,
    min_expected_candidate_fraction: float,
    cross_validation_folds: int,
) -> dict[str, Any]:
    comparisons = compare_candidate_vs_baseline(rows)
    scenario_rows = {}
    for scenario in scenarios:
        comparison = comparisons.get(scenario, {})
        expected_model = expected_model_for_scenario(
            scenario,
            defocus_radius,
            observed_motion_blur=observed_motion_blur,
            observed_motion_angle=observed_motion_angle,
        )
        candidate_rows = [
            row
            for row in rows
            if row["scenario"] == scenario and row["method"] == "phase_photometric_fringe_candidate_reprojection"
        ]
        selected_counts = merge_counts(row.get("selected_counts") for row in candidate_rows)
        selected_total = sum(selected_counts.values())
        expected_selected = selected_counts.get(expected_model, 0)
        expected_fraction = safe_ratio(float(expected_selected), float(selected_total))
        cv_failures = sum(
            int(row.get("cv_solvepnp_failures") or 0)
            for row in candidate_rows
        )
        checks = {
            "has_candidate_and_baseline": comparison.get("candidate_runs", 0) > 0
            and comparison.get("baseline_runs", 0) > 0,
            "calib_rms_ratio_within_limit": optional_ratio_leq(comparison.get("calib_rms_ratio_median"), max_calib_rms_ratio),
            "fx_std_ratio_within_limit": optional_ratio_leq(comparison.get("fx_std_ratio_median"), max_fx_std_ratio),
            "expected_candidate_fraction_within_limit": expected_fraction is not None
            and expected_fraction >= min_expected_candidate_fraction,
            "cv_solvepnp_failures_within_limit": cv_failures <= max_cv_solvepnp_failures,
        }
        if cross_validation_folds > 1:
            checks["cv_reprojection_ratio_within_limit"] = optional_ratio_leq(
                comparison.get("cv_reprojection_ratio_median"),
                max_cv_reprojection_ratio,
            )
        accepted = all(checks.values())
        scenario_rows[scenario] = {
            "accepted": accepted,
            "expected_model": expected_model,
            "selected_counts": selected_counts,
            "expected_model_fraction": expected_fraction,
            "cv_solvepnp_failures": cv_failures,
            "checks": checks,
            "ratios": {
                "calib_rms_ratio_median": comparison.get("calib_rms_ratio_median"),
                "fx_std_ratio_median": comparison.get("fx_std_ratio_median"),
                "cv_reprojection_ratio_median": comparison.get("cv_reprojection_ratio_median"),
            },
        }
    return {
        "accepted": all(row["accepted"] for row in scenario_rows.values()) if scenario_rows else False,
        "limits": {
            "max_calib_rms_ratio": max_calib_rms_ratio,
            "max_fx_std_ratio": max_fx_std_ratio,
            "max_cv_reprojection_ratio": max_cv_reprojection_ratio,
            "max_cv_solvepnp_failures": max_cv_solvepnp_failures,
            "min_expected_candidate_fraction": min_expected_candidate_fraction,
        },
        "scenarios": scenario_rows,
    }


def expected_model_for_scenario(
    scenario: str,
    defocus_radius: float,
    observed_motion_blur: float,
    observed_motion_angle: float,
) -> str:
    radius = f"{defocus_radius:g}"
    if scenario == "elliptic_defocus":
        return f"elliptic:{radius}"
    if scenario == "motion_plus_defocus":
        return f"motion:{radius}:{observed_motion_blur:g}:{observed_motion_angle:g}"
    if scenario == "gamma_blacklevel_mismatch":
        return f"gamma_blacklevel:{radius}"
    return f"simple:{radius}"


def optional_ratio_leq(value: float | None, limit: float) -> bool:
    return value is not None and value <= limit


def parse_float_list(raw: str, default_value: float) -> list[float]:
    values = [float(item.strip()) for item in raw.split(",") if item.strip()]
    return values or [float(default_value)]


def median(values: Any) -> float | None:
    clean = [float(value) for value in values if value is not None]
    if not clean:
        return None
    return float(np.median(np.asarray(clean, dtype=np.float64)))


def merge_counts(counts_iter: Any) -> dict[str, int]:
    merged: dict[str, int] = {}
    for counts in counts_iter:
        if not counts:
            continue
        for key, value in counts.items():
            merged[key] = merged.get(key, 0) + int(value)
    return merged


def safe_ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator <= 1e-12:
        return None
    return float(numerator / denominator)


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Phase Reprojection Validation Sweep",
        "",
        f"- status: {report['status']}",
        f"- accepted: {report['acceptance']['accepted']}",
        f"- scenarios: {', '.join(report['run_config']['scenarios'])}",
        f"- repeats: {report['run_config']['repeats']}",
        f"- views per run: {report['run_config']['num_views']}",
        f"- cross-validation folds: {report['run_config']['cross_validation_folds']}",
        "",
        "## Acceptance",
        "",
        "| scenario | accepted | expected model | selected fraction | calib ratio | fx std ratio | CV ratio | CV failures |",
        "|---|---:|---|---:|---:|---:|---:|---:|",
    ]
    for scenario, row in report["acceptance"]["scenarios"].items():
        ratios = row["ratios"]
        lines.append(
            "| "
            + " | ".join(
                [
                    scenario,
                    str(row["accepted"]),
                    row["expected_model"],
                    format_optional(row.get("expected_model_fraction")),
                    format_optional(ratios.get("calib_rms_ratio_median")),
                    format_optional(ratios.get("fx_std_ratio_median")),
                    format_optional(ratios.get("cv_reprojection_ratio_median")),
                    str(row.get("cv_solvepnp_failures", 0)),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Candidate Vs Baseline",
            "",
            "| scenario | calib RMS ratio | fx std ratio | CV reproj ratio |",
            "|---|---:|---:|---:|",
        ]
    )
    for scenario, row in report["summary"]["candidate_vs_baseline"].items():
        lines.append(
            "| "
            + " | ".join(
                [
                    scenario,
                    format_optional(row.get("calib_rms_ratio_median")),
                    format_optional(row.get("fx_std_ratio_median")),
                    format_optional(row.get("cv_reprojection_ratio_median")),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Method Medians",
            "",
            "| scenario | method | runs | center RMS | calib RMS | fx std | CV reproj RMS | selected counts |",
            "|---|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    for key, row in report["summary"].items():
        if key == "candidate_vs_baseline":
            continue
        scenario, method = key.split("/", 1)
        lines.append(
            "| "
            + " | ".join(
                [
                    scenario,
                    method,
                    str(row["runs"]),
                    format_optional(row.get("center_rms_median_px")),
                    format_optional(row.get("calib_rms_median_px")),
                    format_optional(row.get("fx_std_median_px")),
                    format_optional(row.get("cv_reprojection_rms_median_px")),
                    format_counts(row.get("selected_counts", {})),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append(
        "Interpretation: ratios below 1 mean the PSF/ISP candidate method improved over ordinary fringe photometric reprojection for that metric."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: float | None) -> str:
    if value is None:
        return "nan"
    return f"{value:.6f}"


def format_counts(counts: dict[str, int]) -> str:
    if not counts:
        return ""
    return ", ".join(f"{key}:{value}" for key, value in sorted(counts.items()))


if __name__ == "__main__":
    raise SystemExit(main())
