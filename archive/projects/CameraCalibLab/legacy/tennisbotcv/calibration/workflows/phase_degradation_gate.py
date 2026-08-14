from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.imaging import motion_kernel
from tennisbotcv.calibration.targets.phase_assets import load_manifest
from tennisbotcv.calibration.workflows.phase_capture_sequence import validate_capture_sequence


@dataclass(frozen=True)
class DegradationScenario:
    name: str
    expected_accepted: bool
    notes: str


DEFAULT_SCENARIOS = (
    DegradationScenario("clean_asset", True, "Undegraded exported asset frames; should pass as a self-test."),
    DegradationScenario("low_contrast_0p25", False, "Contrast is reduced to 25%; phase amplitude gate should reject it."),
    DegradationScenario("motion_x_5", False, "Mild horizontal smear; high-precision axis balance should reject it."),
    DegradationScenario("motion_y_5", False, "Mild vertical smear; high-precision axis balance should reject it."),
    DegradationScenario("motion_x_8", False, "Moderate horizontal smear; axis balance should reject it."),
    DegradationScenario("motion_y_8", False, "Moderate vertical smear; axis balance should reject it."),
    DegradationScenario("motion_x_12", False, "Stronger horizontal smear; axis balance should reject it."),
    DegradationScenario("motion_y_12", False, "Stronger vertical smear; axis balance should reject it."),
    DegradationScenario("motion_x_31", False, "Strong horizontal smear; x/y phase axis balance should reject it."),
    DegradationScenario("motion_y_31", False, "Strong vertical smear; x/y phase axis balance should reject it."),
    DegradationScenario("overexposed_clip", False, "Strong gain and offset create clipping; clip gate should reject it."),
)


def run_degradation_gate_sweep(args: Any, output_dir: Path) -> dict[str, Any]:
    manifest_path = Path(args.manifest)
    manifest = load_manifest(manifest_path)
    asset_frames = load_asset_frames(manifest_path, manifest)
    scenario_rows = []
    for scenario in DEFAULT_SCENARIOS:
        scenario_dir = output_dir / scenario.name / "frames"
        scenario_dir.mkdir(parents=True, exist_ok=True)
        frames = degrade_frames(asset_frames, scenario.name)
        write_frames(scenario_dir, frames)
        report, _ = validate_capture_sequence(
            manifest_path=manifest_path,
            manifest=manifest,
            capture_glob="",
            frames_dir=scenario_dir,
            image_corners_arg="",
            patch_size_px=args.patch_size,
            max_decode_rms_px=args.max_decode_rms,
            max_decode_p95_px=args.max_decode_p95,
            max_clip_fraction=args.max_clip_fraction,
            max_mean_residual_gray=args.max_mean_residual_gray,
            min_phase_contrast_ratio=args.min_phase_contrast_ratio,
            min_phase_axis_balance=args.min_phase_axis_balance,
        )
        scenario_output = output_dir / scenario.name
        (scenario_output / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        scenario_rows.append(summarize_scenario(scenario, report, scenario_output / "result.json"))
    accepted = all(row["matched_expectation"] for row in scenario_rows)
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready" if accepted else "partial",
        "accepted": accepted,
        "manifest_path": str(manifest_path),
        "limits": {
            "patch_size_px": int(args.patch_size),
            "max_decode_rms_px": float(args.max_decode_rms),
            "max_decode_p95_px": float(args.max_decode_p95),
            "max_clip_fraction": float(args.max_clip_fraction),
            "max_mean_residual_gray": float(args.max_mean_residual_gray),
            "min_phase_contrast_ratio": float(args.min_phase_contrast_ratio),
            "min_phase_axis_balance": float(args.min_phase_axis_balance),
        },
        "scenarios": scenario_rows,
    }


def load_asset_frames(manifest_path: Path, manifest: dict[str, Any]) -> list[np.ndarray]:
    frames = []
    for frame_record in manifest.get("frames", []):
        path = manifest_path.parent / str(frame_record.get("path", ""))
        frame = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if frame is None:
            raise RuntimeError(f"Failed to load asset frame: {path}")
        frames.append(frame)
    return frames


def degrade_frames(frames: list[np.ndarray], scenario: str) -> list[np.ndarray]:
    if scenario == "clean_asset":
        return [frame.copy() for frame in frames]
    if scenario == "low_contrast_0p25":
        return [apply_contrast(frame, 0.25, 128.0) for frame in frames]
    if scenario == "motion_x_5":
        return [apply_motion(frame, 5.0, 0.0) for frame in frames]
    if scenario == "motion_y_5":
        return [apply_motion(frame, 5.0, 90.0) for frame in frames]
    if scenario == "motion_x_8":
        return [apply_motion(frame, 8.0, 0.0) for frame in frames]
    if scenario == "motion_y_8":
        return [apply_motion(frame, 8.0, 90.0) for frame in frames]
    if scenario == "motion_x_12":
        return [apply_motion(frame, 12.0, 0.0) for frame in frames]
    if scenario == "motion_y_12":
        return [apply_motion(frame, 12.0, 90.0) for frame in frames]
    if scenario == "motion_x_31":
        return [apply_motion(frame, 31.0, 0.0) for frame in frames]
    if scenario == "motion_y_31":
        return [apply_motion(frame, 31.0, 90.0) for frame in frames]
    if scenario == "overexposed_clip":
        return [clip_uint8(frame.astype(np.float32) * 2.2 + 58.0) for frame in frames]
    raise ValueError(scenario)


def apply_contrast(frame: np.ndarray, scale: float, center: float) -> np.ndarray:
    return clip_uint8(center + scale * (frame.astype(np.float32) - center))


def apply_motion(frame: np.ndarray, length_px: float, angle_deg: float) -> np.ndarray:
    blurred = cv2.filter2D(
        frame.astype(np.float32) / 255.0,
        -1,
        motion_kernel(length_px, angle_deg),
        borderType=cv2.BORDER_REFLECT101,
    )
    return clip_uint8(blurred * 255.0)


def clip_uint8(image: np.ndarray) -> np.ndarray:
    return np.clip(np.round(image), 0, 255).astype(np.uint8)


def write_frames(frames_dir: Path, frames: list[np.ndarray]) -> None:
    for index, frame in enumerate(frames):
        cv2.imwrite(str(frames_dir / f"phase_{index:02d}.png"), frame)


def summarize_scenario(
    scenario: DegradationScenario,
    report: dict[str, Any],
    result_path: Path,
) -> dict[str, Any]:
    phase_contrast = report.get("phase_contrast_check", {})
    failed_checks = [key for key, value in report.get("gate_checks", {}).items() if not value]
    accepted = bool(report.get("accepted"))
    return {
        "name": scenario.name,
        "expected_accepted": scenario.expected_accepted,
        "observed_accepted": accepted,
        "matched_expectation": accepted == scenario.expected_accepted,
        "status": report.get("status"),
        "notes": scenario.notes,
        "result_path": str(result_path),
        "failed_checks": failed_checks,
        "decode_rms_px": report.get("decode", {}).get("center_rms_px"),
        "decode_p95_px": report.get("decode", {}).get("center_p95_px"),
        "phase_contrast_ratio": phase_contrast.get("median_contrast_ratio"),
        "phase_axis_balance": phase_contrast.get("axis_balance_ratio"),
        "max_clip_fraction": report.get("rectified_frame_checks", {}).get("max_zero_or_saturated_fraction"),
        "mean_residual_rms_gray": report.get("mean_sequence_check", {}).get("mean_residual_rms_gray"),
    }


def write_summary(path: Path, result: dict[str, Any]) -> None:
    lines = [
        "# Phase Capture Degradation Gate Sweep",
        "",
        f"- status: {result['status']}",
        f"- accepted: {result['accepted']}",
        "",
        "| scenario | expected accepted | observed accepted | match | contrast ratio | axis balance | decode RMS | failed checks |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in result["scenarios"]:
        lines.append(
            "| "
            + " | ".join(
                [
                    row["name"],
                    str(row["expected_accepted"]),
                    str(row["observed_accepted"]),
                    str(row["matched_expectation"]),
                    format_optional(row.get("phase_contrast_ratio")),
                    format_optional(row.get("phase_axis_balance")),
                    format_optional(row.get("decode_rms_px")),
                    ", ".join(row.get("failed_checks", [])),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append(
        "Interpretation: clean_asset should pass, while degraded phase sequences should be rejected before entering calibration."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: Any) -> str:
    if value is None:
        return "nan"
    return f"{float(value):.6f}"
