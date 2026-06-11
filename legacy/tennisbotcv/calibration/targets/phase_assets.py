from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.detection import estimate_fringe_xy_center, estimate_phase_center
from tennisbotcv.calibration.math_utils import percentile, rms
from tennisbotcv.calibration.models import ArtifactStatus, json_ready, utc_now_iso
from tennisbotcv.calibration.targets.phase_render import PhaseCondition, PhaseRunConfig
from tennisbotcv.calibration.targets.phase_schema import (
    expected_frame_count,
    high_pitch_from_target,
    low_frequency_multiplier_from_target,
    low_pitch_from_target,
    phase_steps_from_target,
    split_multifrequency_fringe_frames,
)


@dataclass(frozen=True)
class PhaseAssetValidationLimits:
    patch_size_px: int
    max_decode_rms_px: float
    max_decode_p95_px: float
    max_clip_fraction: float

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseAssetGateChecks:
    frame_count_match: bool
    dimensions_match: bool
    no_missing_frames: bool
    display_references_all_frames: bool
    decode_has_no_failures: bool
    decode_rms_within_limit: bool
    decode_p95_within_limit: bool
    clip_fraction_within_limit: bool

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseAssetFrameRecord:
    index: int
    path: str
    exists: bool
    width_px: int | None = None
    height_px: int | None = None
    min_intensity: int | None = None
    mean_intensity: float | None = None
    max_intensity: int | None = None
    zero_fraction: float | None = None
    saturated_fraction: float | None = None

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseAssetFrameChecks:
    expected_frame_count: int | None
    observed_frame_count: int
    manifest_frame_count: int
    frame_count_match: bool
    target_shape_px: list[int]
    unique_shapes_px: list[list[int]]
    dimensions_match: bool
    max_zero_or_saturated_fraction: float | None
    clip_fraction_within_limit: bool
    frames: list[PhaseAssetFrameRecord]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseAssetDisplayCheck:
    path: str
    exists: bool
    references_all_frames: bool
    missing_references: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseAssetDecodeSample:
    index: int
    truth_px: list[float]
    estimate_px: list[float] | None
    error_px: float | None
    failure: str | None

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseAssetDecodeReport:
    method: str
    control_points: int
    successes: int
    failures: int
    center_rms_px: float | None
    center_median_px: float | None
    center_p95_px: float | None
    center_max_px: float | None
    samples: list[PhaseAssetDecodeSample]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseAssetValidationReport:
    created_at: str
    status: ArtifactStatus
    accepted: bool
    manifest_path: str
    target: dict[str, Any]
    limits: PhaseAssetValidationLimits
    gate_checks: PhaseAssetGateChecks
    frame_checks: PhaseAssetFrameChecks
    display_check: PhaseAssetDisplayCheck
    decode: PhaseAssetDecodeReport
    warnings: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def load_manifest(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def validate_assets(
    manifest_path: Path,
    manifest: dict[str, Any],
    patch_size_px: int,
    max_decode_rms_px: float,
    max_decode_p95_px: float,
    max_clip_fraction: float,
) -> dict[str, Any]:
    base_dir = manifest_path.parent
    target = manifest.get("target", {})
    frames_manifest = manifest.get("frames", [])
    expected_frame_count_value = expected_frames(target)
    frames, frame_rows, warnings = load_frames(base_dir, frames_manifest)
    frame_checks = validate_frame_checks(
        frames=frames,
        frame_rows=frame_rows,
        target=target,
        expected_frame_count=expected_frame_count_value,
        max_clip_fraction=max_clip_fraction,
    )
    display_check = validate_display_html(base_dir, manifest)
    centers = np.asarray(manifest.get("geometry", {}).get("centers_px", []), dtype=np.float64)
    decode_report = decode_centers_report(
        frames=frames,
        centers=centers,
        target=target,
        patch_size_px=patch_size_px,
    )
    gate_checks = PhaseAssetGateChecks(
        frame_count_match=bool(frame_checks.frame_count_match),
        dimensions_match=bool(frame_checks.dimensions_match),
        no_missing_frames=len(frame_rows) == len(frames_manifest) and all(row.exists for row in frame_rows),
        display_references_all_frames=bool(display_check.references_all_frames),
        decode_has_no_failures=decode_report.failures == 0,
        decode_rms_within_limit=optional_leq(decode_report.center_rms_px, max_decode_rms_px),
        decode_p95_within_limit=optional_leq(decode_report.center_p95_px, max_decode_p95_px),
        clip_fraction_within_limit=bool(frame_checks.clip_fraction_within_limit),
    )
    accepted = all(gate_checks.to_json_dict().values())
    if expected_frame_count_value is None:
        warnings.append(f"unknown active_pattern={target.get('active_pattern')!r}; frame-count gate is disabled")
    return PhaseAssetValidationReport(
        created_at=utc_now_iso(),
        status=ArtifactStatus.READY if accepted else ArtifactStatus.BLOCKED,
        accepted=accepted,
        manifest_path=str(manifest_path),
        target=target,
        limits=PhaseAssetValidationLimits(
            patch_size_px=int(patch_size_px),
            max_decode_rms_px=float(max_decode_rms_px),
            max_decode_p95_px=float(max_decode_p95_px),
            max_clip_fraction=float(max_clip_fraction),
        ),
        gate_checks=gate_checks,
        frame_checks=frame_checks,
        display_check=display_check,
        decode=decode_report,
        warnings=warnings,
    ).to_json_dict()


def expected_frames(target: dict[str, Any]) -> int | None:
    return expected_frame_count(target)


def load_frames(
    base_dir: Path,
    frame_records: list[dict[str, Any]],
) -> tuple[list[np.ndarray], list[PhaseAssetFrameRecord], list[str]]:
    frames: list[np.ndarray] = []
    rows: list[PhaseAssetFrameRecord] = []
    warnings: list[str] = []
    for record in frame_records:
        relative_path = str(record.get("path", ""))
        path = base_dir / relative_path
        row = PhaseAssetFrameRecord(
            index=int(record.get("index", len(rows))),
            path=relative_path,
            exists=path.exists(),
        )
        if not path.exists():
            warnings.append(f"missing frame: {relative_path}")
            rows.append(row)
            continue
        frame = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if frame is None:
            warnings.append(f"failed to read frame: {relative_path}")
            rows.append(row)
            continue
        frames.append(frame)
        rows.append(
            PhaseAssetFrameRecord(
                index=row.index,
                path=row.path,
                exists=True,
                **frame_stats(frame),
            )
        )
    return frames, rows, warnings


def frame_stats(frame: np.ndarray) -> dict[str, Any]:
    total = float(frame.size)
    zeros = int(np.count_nonzero(frame == 0))
    saturated = int(np.count_nonzero(frame == 255))
    return {
        "width_px": int(frame.shape[1]),
        "height_px": int(frame.shape[0]),
        "min_intensity": int(np.min(frame)),
        "mean_intensity": float(np.mean(frame)),
        "max_intensity": int(np.max(frame)),
        "zero_fraction": float(zeros / total),
        "saturated_fraction": float(saturated / total),
    }


def validate_frame_checks(
    frames: list[np.ndarray],
    frame_rows: list[PhaseAssetFrameRecord],
    target: dict[str, Any],
    expected_frame_count: int | None,
    max_clip_fraction: float,
) -> PhaseAssetFrameChecks:
    shapes = [(int(frame.shape[1]), int(frame.shape[0])) for frame in frames]
    unique_shapes = sorted(set(shapes))
    target_shape = (
        int(target.get("texture_width_px", -1)),
        int(target.get("texture_height_px", -1)),
    )
    clip_fractions = [
        max(float(row.zero_fraction or 0.0), float(row.saturated_fraction or 0.0))
        for row in frame_rows
        if row.exists
    ]
    return PhaseAssetFrameChecks(
        expected_frame_count=expected_frame_count,
        observed_frame_count=len(frames),
        manifest_frame_count=len(frame_rows),
        frame_count_match=expected_frame_count is None or len(frames) == expected_frame_count,
        target_shape_px=list(target_shape),
        unique_shapes_px=[list(shape) for shape in unique_shapes],
        dimensions_match=bool(unique_shapes) and unique_shapes == [target_shape],
        max_zero_or_saturated_fraction=max(clip_fractions) if clip_fractions else None,
        clip_fraction_within_limit=all(value <= max_clip_fraction for value in clip_fractions),
        frames=frame_rows,
    )


def validate_display_html(base_dir: Path, manifest: dict[str, Any]) -> PhaseAssetDisplayCheck:
    display = manifest.get("display", {})
    html_path = base_dir / str(display.get("html", "display.html"))
    frame_paths = [str(frame.get("path", "")) for frame in manifest.get("frames", [])]
    if not html_path.exists():
        return PhaseAssetDisplayCheck(
            path=str(html_path.relative_to(base_dir)),
            exists=False,
            references_all_frames=False,
            missing_references=frame_paths,
        )
    text = html_path.read_text(encoding="utf-8")
    missing = [path for path in frame_paths if path not in text]
    return PhaseAssetDisplayCheck(
        path=str(html_path.relative_to(base_dir)),
        exists=True,
        references_all_frames=len(missing) == 0,
        missing_references=missing,
    )


def decode_centers(
    frames: list[np.ndarray],
    centers: np.ndarray,
    target: dict[str, Any],
    patch_size_px: int,
) -> dict[str, Any]:
    return decode_centers_report(
        frames=frames,
        centers=centers,
        target=target,
        patch_size_px=patch_size_px,
    ).to_json_dict()


def decode_centers_report(
    frames: list[np.ndarray],
    centers: np.ndarray,
    target: dict[str, Any],
    patch_size_px: int,
) -> PhaseAssetDecodeReport:
    if len(frames) == 0 or len(centers) == 0:
        return empty_decode_report(target, centers)
    pattern = str(target.get("active_pattern", ""))
    phase_steps = phase_steps_from_target(target)
    pitch_px = high_pitch_from_target(target)
    low_pitch_px = low_pitch_from_target(target)
    estimates: list[PhaseAssetDecodeSample] = []
    errors: list[float] = []
    failures = 0
    for index, truth in enumerate(centers):
        patches, origin = crop_frame_stack(frames, truth, patch_size_px)
        if patches is None or origin is None:
            failures += 1
            estimates.append(
                PhaseAssetDecodeSample(
                    index=index,
                    truth_px=truth.tolist(),
                    estimate_px=None,
                    error_px=None,
                    failure="crop_out_of_bounds",
                )
            )
            continue
        local_initial = truth - origin
        estimate_local = estimate_center_from_patches(
            pattern=pattern,
            patches=patches,
            initial_center=local_initial,
            pitch_px=pitch_px,
            low_pitch_px=low_pitch_px,
            phase_steps=phase_steps,
            target=target,
        )
        if estimate_local is None:
            failures += 1
            estimates.append(
                PhaseAssetDecodeSample(
                    index=index,
                    truth_px=truth.tolist(),
                    estimate_px=None,
                    error_px=None,
                    failure="decode_failed",
                )
            )
            continue
        estimate = estimate_local + origin
        error = float(np.linalg.norm(estimate - truth))
        errors.append(error)
        estimates.append(
            PhaseAssetDecodeSample(
                index=index,
                truth_px=truth.tolist(),
                estimate_px=estimate.tolist(),
                error_px=error,
                failure=None,
            )
        )
    return PhaseAssetDecodeReport(
        method=decode_method_name(pattern),
        control_points=int(len(centers)),
        successes=int(len(errors)),
        failures=int(failures),
        center_rms_px=rms(errors),
        center_median_px=float(np.median(np.asarray(errors, dtype=np.float64))) if errors else None,
        center_p95_px=percentile(errors, 95),
        center_max_px=max(errors) if errors else None,
        samples=estimates,
    )


def empty_decode_report(target: dict[str, Any], centers: np.ndarray) -> PhaseAssetDecodeReport:
    return PhaseAssetDecodeReport(
        method=decode_method_name(str(target.get("active_pattern", ""))),
        control_points=int(len(centers)),
        successes=0,
        failures=int(len(centers)),
        center_rms_px=None,
        center_median_px=None,
        center_p95_px=None,
        center_max_px=None,
        samples=[],
    )


def crop_frame_stack(
    frames: list[np.ndarray],
    center: np.ndarray,
    patch_size_px: int,
) -> tuple[list[np.ndarray] | None, np.ndarray | None]:
    if not frames:
        return None, None
    height, width = frames[0].shape[:2]
    if any(frame.shape[:2] != (height, width) for frame in frames):
        return None, None
    half = patch_size_px // 2
    x0 = int(round(float(center[0]))) - half
    y0 = int(round(float(center[1]))) - half
    x1 = x0 + patch_size_px
    y1 = y0 + patch_size_px
    if x0 < 0 or y0 < 0 or x1 > width or y1 > height:
        return None, None
    patches = [frame[y0:y1, x0:x1] for frame in frames]
    return patches, np.asarray([x0, y0], dtype=np.float64)


def estimate_center_from_patches(
    pattern: str,
    patches: list[np.ndarray],
    initial_center: np.ndarray,
    pitch_px: float,
    low_pitch_px: float,
    phase_steps: int,
    target: dict[str, Any],
) -> np.ndarray | None:
    if pattern == "fringe_xy":
        return estimate_fringe_xy_center(
            phase_frames=patches,
            initial_center=initial_center,
            pitch_px=pitch_px,
            phase_steps=phase_steps,
        )
    if pattern == "fringe_xy_multifrequency":
        from tennisbotcv.calibration.optimization.photometric_objective import (
            estimate_multifrequency_fringe_photometric_center,
        )

        lowfreq_frames, highfreq_frames = split_multifrequency_fringe_frames(patches, phase_steps)
        return estimate_multifrequency_fringe_photometric_center(
            highfreq_frames=highfreq_frames,
            lowfreq_frames=lowfreq_frames,
            initial_center=initial_center,
            high_pitch_px=pitch_px,
            low_pitch_px=low_pitch_px,
            phase_steps=phase_steps,
            run_config=phase_run_config_for_patch(target, patch_size_px=patches[0].shape[0]),
            condition=photometric_condition_from_target(target),
        )
    if pattern == "circular":
        return estimate_phase_center(
            phase_frames=patches,
            initial_center=initial_center,
            pitch_px=pitch_px,
        )
    return None


def phase_run_config_for_patch(target: dict[str, Any], patch_size_px: int) -> PhaseRunConfig:
    high_pitch = high_pitch_from_target(target)
    return PhaseRunConfig(
        patch_size_px=int(patch_size_px),
        repeats=0,
        disk_radius_px=15.0,
        ring_pitch_px=high_pitch,
        lowfreq_multiplier=low_frequency_multiplier_from_target(target),
        edge_width_px=0.8,
        center_jitter_px=0.0,
        phase_steps=int(target.get("phase_steps", 4)),
        seed=20260610,
    )


def photometric_condition_from_target(target: dict[str, Any]) -> PhaseCondition:
    model = target.get("photometric_model", {})
    return PhaseCondition(
        defocus_radius_px=float(model.get("defocus_radius_px", 0.0)),
        gaussian_sigma_px=float(model.get("gaussian_sigma_px", 0.0)),
        read_noise_e=float(model.get("read_noise_e", 0.0)),
        full_well_e=float(model.get("full_well_e", 9000.0)),
        bit_depth=int(model.get("bit_depth", 8)),
        gamma=float(model.get("gamma", 1.0)),
        black_level=float(model.get("black_level", 0.0)),
        exposure=float(model.get("exposure", 1.0)),
        shot_noise=bool(model.get("shot_noise", False)),
    )


def decode_method_name(pattern: str) -> str:
    if pattern == "fringe_xy":
        return "phase_fringe_xy_self_decode"
    if pattern == "fringe_xy_multifrequency":
        return "phase_photometric_fringe_xy_multifrequency_self_decode"
    if pattern == "circular":
        return "phase_circular_self_decode"
    return "unknown"


def optional_leq(value: float | None, limit: float) -> bool:
    return value is not None and value <= limit


def optional_ge(value: float | None, limit: float) -> bool:
    return value is not None and value >= limit


def write_overlay(path: Path, report: dict[str, Any]) -> None:
    frame_rows = report["frame_checks"]["frames"]
    manifest_path = Path(report["manifest_path"])
    existing_rows = [row for row in frame_rows if row.get("exists", False)]
    if not existing_rows:
        return
    first_frame_path = manifest_path.parent / existing_rows[0]["path"]
    frame = cv2.imread(str(first_frame_path), cv2.IMREAD_GRAYSCALE)
    if frame is None:
        return
    overlay = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    for sample in report["decode"]["samples"]:
        truth = np.asarray(sample["truth_px"], dtype=np.float64)
        cv2.circle(overlay, (int(round(truth[0])), int(round(truth[1]))), 4, (0, 200, 0), 1)
        if sample["estimate_px"] is not None:
            estimate = np.asarray(sample["estimate_px"], dtype=np.float64)
            cv2.drawMarker(
                overlay,
                (int(round(estimate[0])), int(round(estimate[1]))),
                (0, 0, 255),
                markerType=cv2.MARKER_CROSS,
                markerSize=11,
                thickness=1,
            )
    cv2.imwrite(str(path), overlay)


def write_summary(path: Path, report: dict[str, Any]) -> None:
    target = report["target"]
    frame_checks = report["frame_checks"]
    decode = report["decode"]
    lines = [
        "# Phase Target Asset Validation",
        "",
        f"- status: {report['status']}",
        f"- accepted: {report['accepted']}",
        f"- active pattern: {target.get('active_pattern')}",
        f"- frames: {frame_checks['observed_frame_count']} / expected {frame_checks['expected_frame_count']}",
        f"- texture size: {target.get('texture_width_px')} x {target.get('texture_height_px')} px",
        f"- decode method: {decode['method']}",
        f"- decode successes: {decode['successes']} / {decode['control_points']}",
        f"- decode RMS: {format_optional(decode['center_rms_px'])} px",
        f"- decode p95: {format_optional(decode['center_p95_px'])} px",
        f"- max clipping fraction: {format_optional(frame_checks['max_zero_or_saturated_fraction'])}",
        "",
        "## Gate Checks",
        "",
        "| check | pass |",
        "|---|---:|",
    ]
    for name, value in report["gate_checks"].items():
        lines.append(f"| {name} | {value} |")
    lines.extend(
        [
            "",
            "## Frame Stats",
            "",
            "| frame | path | size | min | mean | max | clip frac |",
            "|---:|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in frame_checks["frames"]:
        size = f"{row.get('width_px', 'missing')}x{row.get('height_px', 'missing')}"
        clip = max(float(row.get("zero_fraction", 0.0)), float(row.get("saturated_fraction", 0.0)))
        lines.append(
            "| "
            + " | ".join(
                [
                    str(row["index"]),
                    str(row["path"]),
                    size,
                    str(row.get("min_intensity", "nan")),
                    format_optional(row.get("mean_intensity")),
                    str(row.get("max_intensity", "nan")),
                    format_optional(clip),
                ]
            )
            + " |"
        )
    if report["warnings"]:
        lines.extend(["", "## Warnings", ""])
        for warning in report["warnings"]:
            lines.append(f"- {warning}")
    lines.append("")
    lines.append(
        "Interpretation: this gate checks the exported active target asset itself; real screen capture "
        "still needs exposure, glare, moire, and focus checks."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: Any) -> str:
    if value is None:
        return "nan"
    if isinstance(value, (bool, str)):
        return str(value)
    return f"{float(value):.6f}"
