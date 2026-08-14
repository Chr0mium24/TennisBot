from __future__ import annotations

from dataclasses import dataclass
import glob
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.models import ArtifactStatus, json_ready, utc_now_iso
from tennisbotcv.calibration.targets.phase_assets import (
    decode_centers,
    expected_frames,
    format_optional,
    frame_stats,
    optional_leq,
)
from tennisbotcv.calibration.targets.phase_schema import phase_axis_groups


IMAGE_EXTENSIONS = ("*.png", "*.jpg", "*.jpeg", "*.tif", "*.tiff", "*.bmp")


@dataclass(frozen=True)
class PhaseCaptureValidationLimits:
    patch_size_px: int
    max_decode_rms_px: float
    max_decode_p95_px: float
    max_clip_fraction: float
    max_mean_residual_gray: float
    min_phase_contrast_ratio: float
    min_phase_axis_balance: float

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseCaptureGateChecks:
    frame_count_match: bool
    capture_dimensions_consistent: bool
    rectification_available: bool
    rectified_dimensions_match: bool
    rectified_clip_fraction_within_limit: bool
    mean_sequence_residual_within_limit: bool
    phase_contrast_ratio_within_limit: bool
    phase_axis_balance_within_limit: bool
    decode_has_no_failures: bool
    decode_rms_within_limit: bool
    decode_p95_within_limit: bool

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseCaptureRectification:
    corner_source: str
    target_corners_px: list[list[float]]
    source_corners_px: list[list[float]] | None

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseCaptureValidationReport:
    created_at: str
    status: ArtifactStatus
    accepted: bool
    manifest_path: str
    path_source: str
    target: dict[str, Any]
    limits: PhaseCaptureValidationLimits
    gate_checks: PhaseCaptureGateChecks
    failed_gate_checks: list[str]
    recommended_actions: list[str]
    rectification: PhaseCaptureRectification
    original_frame_checks: dict[str, Any]
    rectified_frame_checks: dict[str, Any]
    mean_sequence_check: dict[str, Any]
    phase_contrast_check: dict[str, Any]
    decode: dict[str, Any]
    warnings: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def validate_capture_sequence(
    manifest_path: Path,
    manifest: dict[str, Any],
    capture_glob: str,
    frames_dir: Path | None,
    image_corners_arg: str,
    patch_size_px: int,
    max_decode_rms_px: float,
    max_decode_p95_px: float,
    max_clip_fraction: float,
    max_mean_residual_gray: float,
    min_phase_contrast_ratio: float,
    min_phase_axis_balance: float,
) -> tuple[dict[str, Any], list[np.ndarray]]:
    target = manifest.get("target", {})
    centers = np.asarray(manifest.get("geometry", {}).get("centers_px", []), dtype=np.float64)
    target_corners = target_plane_corners(manifest)
    capture_paths, path_source, warnings = resolve_capture_paths(
        manifest_path=manifest_path,
        manifest=manifest,
        capture_glob=capture_glob,
        frames_dir=frames_dir,
    )
    frames, frame_rows, load_warnings = load_capture_frames(capture_paths)
    warnings.extend(load_warnings)
    expected_count = expected_frames(target)
    original_checks = summarize_frame_stack(
        frames=frames,
        frame_rows=frame_rows,
        expected_count=expected_count,
        target=target,
        max_clip_fraction=max_clip_fraction,
    )
    source_corners, corner_source, corner_warnings = resolve_source_corners(
        image_corners_arg=image_corners_arg,
        frames=frames,
        target=target,
        target_corners=target_corners,
    )
    warnings.extend(corner_warnings)
    rectified_frames = rectify_frames(
        frames=frames,
        source_corners=source_corners,
        target_corners=target_corners,
        target=target,
    )
    existing_rows = [row for row in frame_rows if row.get("exists", False)]
    rectified_rows = []
    for index, frame in enumerate(rectified_frames):
        source_path = existing_rows[index]["path"] if index < len(existing_rows) else f"loaded_frame_{index}"
        rectified_rows.append({"index": index, "path": source_path, "exists": True, **frame_stats(frame)})
    rectified_checks = summarize_frame_stack(
        frames=rectified_frames,
        frame_rows=rectified_rows,
        expected_count=expected_count,
        target=target,
        max_clip_fraction=max_clip_fraction,
    )
    mean_check = frame_mean_sequence_check(manifest=manifest, rectified_rows=rectified_rows)
    decode_report = decode_centers(
        frames=rectified_frames,
        centers=centers,
        target=target,
        patch_size_px=patch_size_px,
    )
    phase_contrast = phase_contrast_check(
        manifest_path=manifest_path,
        manifest=manifest,
        rectified_frames=rectified_frames,
        centers=centers,
        patch_size_px=patch_size_px,
    )
    gate_checks = PhaseCaptureGateChecks(
        frame_count_match=bool(original_checks["frame_count_match"]),
        capture_dimensions_consistent=bool(original_checks["dimensions_consistent"]),
        rectification_available=source_corners is not None and len(rectified_frames) == len(frames),
        rectified_dimensions_match=bool(rectified_checks["dimensions_match_target"]),
        rectified_clip_fraction_within_limit=bool(rectified_checks["clip_fraction_within_limit"]),
        mean_sequence_residual_within_limit=optional_leq(
            mean_check["mean_residual_rms_gray"], max_mean_residual_gray
        ),
        phase_contrast_ratio_within_limit=optional_ge(
            phase_contrast["median_contrast_ratio"], min_phase_contrast_ratio
        ),
        phase_axis_balance_within_limit=optional_ge(phase_contrast["axis_balance_ratio"], min_phase_axis_balance),
        decode_has_no_failures=decode_report["failures"] == 0,
        decode_rms_within_limit=optional_leq(decode_report["center_rms_px"], max_decode_rms_px),
        decode_p95_within_limit=optional_leq(decode_report["center_p95_px"], max_decode_p95_px),
    )
    gate_check_payload = gate_checks.to_json_dict()
    failed_checks = failed_gate_checks(gate_check_payload)
    accepted = all(gate_check_payload.values())
    return (
        PhaseCaptureValidationReport(
            created_at=utc_now_iso(),
            status=ArtifactStatus.READY if accepted else ArtifactStatus.BLOCKED,
            accepted=accepted,
            manifest_path=str(manifest_path),
            path_source=path_source,
            target=target,
            limits=PhaseCaptureValidationLimits(
                patch_size_px=int(patch_size_px),
                max_decode_rms_px=float(max_decode_rms_px),
                max_decode_p95_px=float(max_decode_p95_px),
                max_clip_fraction=float(max_clip_fraction),
                max_mean_residual_gray=float(max_mean_residual_gray),
                min_phase_contrast_ratio=float(min_phase_contrast_ratio),
                min_phase_axis_balance=float(min_phase_axis_balance),
            ),
            gate_checks=gate_checks,
            failed_gate_checks=failed_checks,
            recommended_actions=recommendations_for_failed_checks(failed_checks),
            rectification=PhaseCaptureRectification(
                corner_source=corner_source,
                target_corners_px=target_corners.tolist(),
                source_corners_px=source_corners.tolist() if source_corners is not None else None,
            ),
            original_frame_checks=original_checks,
            rectified_frame_checks=rectified_checks,
            mean_sequence_check=mean_check,
            phase_contrast_check=phase_contrast,
            decode=decode_report,
            warnings=warnings,
        ).to_json_dict(),
        rectified_frames,
    )


def resolve_capture_paths(
    manifest_path: Path,
    manifest: dict[str, Any],
    capture_glob: str,
    frames_dir: Path | None,
) -> tuple[list[Path], str, list[str]]:
    warnings: list[str] = []
    if capture_glob:
        paths = [Path(item) for item in sorted(glob.glob(capture_glob))]
        return paths, f"glob:{capture_glob}", warnings
    if frames_dir is not None:
        paths: list[Path] = []
        for extension in IMAGE_EXTENSIONS:
            paths.extend(sorted(frames_dir.glob(extension)))
        unique_paths = sorted(set(paths))
        return unique_paths, f"dir:{frames_dir}", warnings
    paths = [manifest_path.parent / str(frame.get("path", "")) for frame in manifest.get("frames", [])]
    warnings.append("using manifest asset frames as capture input; this is a self-test, not a real camera capture")
    return paths, "manifest_asset_frames", warnings


def load_capture_frames(paths: list[Path]) -> tuple[list[np.ndarray], list[dict[str, Any]], list[str]]:
    frames: list[np.ndarray] = []
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    for index, path in enumerate(paths):
        row: dict[str, Any] = {"index": index, "path": str(path), "exists": path.exists()}
        if not path.exists():
            warnings.append(f"missing captured frame: {path}")
            rows.append(row)
            continue
        frame = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if frame is None:
            warnings.append(f"failed to read captured frame: {path}")
            row["exists"] = False
            rows.append(row)
            continue
        frames.append(frame)
        row.update(frame_stats(frame))
        rows.append(row)
    return frames, rows, warnings


def summarize_frame_stack(
    frames: list[np.ndarray],
    frame_rows: list[dict[str, Any]],
    expected_count: int | None,
    target: dict[str, Any],
    max_clip_fraction: float,
) -> dict[str, Any]:
    shapes = [(int(frame.shape[1]), int(frame.shape[0])) for frame in frames]
    unique_shapes = sorted(set(shapes))
    target_shape = (
        int(target.get("texture_width_px", -1)),
        int(target.get("texture_height_px", -1)),
    )
    clip_fractions = [
        max(float(row.get("zero_fraction", 0.0)), float(row.get("saturated_fraction", 0.0)))
        for row in frame_rows
        if row.get("exists", False)
    ]
    return {
        "expected_frame_count": expected_count,
        "observed_frame_count": len(frames),
        "path_count": len(frame_rows),
        "frame_count_match": expected_count is None or len(frames) == expected_count,
        "unique_shapes_px": [list(shape) for shape in unique_shapes],
        "dimensions_consistent": len(unique_shapes) == 1,
        "target_shape_px": list(target_shape),
        "dimensions_match_target": bool(unique_shapes) and unique_shapes == [target_shape],
        "max_zero_or_saturated_fraction": max(clip_fractions) if clip_fractions else None,
        "clip_fraction_within_limit": all(value <= max_clip_fraction for value in clip_fractions),
        "frames": frame_rows,
    }


def target_plane_corners(manifest: dict[str, Any]) -> np.ndarray:
    geometry_corners = manifest.get("geometry", {}).get("corners_px")
    if geometry_corners is not None:
        return np.asarray(geometry_corners, dtype=np.float64)
    target = manifest.get("target", {})
    width = float(target.get("texture_width_px", 0))
    height = float(target.get("texture_height_px", 0))
    return np.asarray(
        [[0.0, 0.0], [width - 1.0, 0.0], [width - 1.0, height - 1.0], [0.0, height - 1.0]],
        dtype=np.float64,
    )


def resolve_source_corners(
    image_corners_arg: str,
    frames: list[np.ndarray],
    target: dict[str, Any],
    target_corners: np.ndarray,
) -> tuple[np.ndarray | None, str, list[str]]:
    warnings: list[str] = []
    if image_corners_arg:
        return parse_corners(image_corners_arg), "user_image_corners", warnings
    if not frames:
        return None, "missing_frames", ["no frames loaded; rectification disabled"]
    target_shape = (int(target.get("texture_width_px", -1)), int(target.get("texture_height_px", -1)))
    frame_shape = (int(frames[0].shape[1]), int(frames[0].shape[0]))
    if frame_shape == target_shape:
        return target_corners.copy(), "identity_same_size", warnings
    height, width = frames[0].shape[:2]
    warnings.append(
        "image corners were not provided; using full captured frame bounds as the target quadrilateral"
    )
    return (
        np.asarray([[0.0, 0.0], [width - 1.0, 0.0], [width - 1.0, height - 1.0], [0.0, height - 1.0]], dtype=np.float64),
        "full_frame_bounds",
        warnings,
    )


def parse_corners(raw: str) -> np.ndarray:
    parts = [item.strip() for item in raw.split(";") if item.strip()]
    if len(parts) != 4:
        raise ValueError("--image-corners must contain four 'x,y' pairs separated by semicolons")
    corners = []
    for part in parts:
        values = [float(value.strip()) for value in part.split(",")]
        if len(values) != 2:
            raise ValueError("--image-corners entries must be 'x,y'")
        corners.append(values)
    return np.asarray(corners, dtype=np.float64)


def rectify_frames(
    frames: list[np.ndarray],
    source_corners: np.ndarray | None,
    target_corners: np.ndarray,
    target: dict[str, Any],
) -> list[np.ndarray]:
    if not frames or source_corners is None:
        return []
    height, width = frames[0].shape[:2]
    if any(frame.shape[:2] != (height, width) for frame in frames):
        return []
    target_width = int(target.get("texture_width_px", 0))
    target_height = int(target.get("texture_height_px", 0))
    if target_width <= 0 or target_height <= 0:
        return []
    if (width, height) == (target_width, target_height) and np.allclose(source_corners, target_corners, atol=1e-9):
        return [frame.copy() for frame in frames]
    homography = cv2.getPerspectiveTransform(
        source_corners.astype(np.float32),
        target_corners.astype(np.float32),
    )
    return [
        cv2.warpPerspective(
            frame,
            homography,
            (target_width, target_height),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
        for frame in frames
    ]


def frame_mean_sequence_check(
    manifest: dict[str, Any],
    rectified_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    expected = np.asarray(
        [float(frame.get("mean_intensity", np.nan)) for frame in manifest.get("frames", [])],
        dtype=np.float64,
    )
    observed = np.asarray(
        [float(row.get("mean_intensity", np.nan)) for row in rectified_rows],
        dtype=np.float64,
    )
    if expected.shape != observed.shape:
        return {
            "expected_frame_means": expected.tolist(),
            "observed_frame_means": observed.tolist(),
            "affine_alpha": None,
            "affine_beta": None,
            "mean_residual_rms_gray": None,
            "mean_residual_max_abs_gray": None,
        }
    finite = np.isfinite(expected) & np.isfinite(observed)
    if np.count_nonzero(finite) < 2:
        return {
            "expected_frame_means": expected.tolist(),
            "observed_frame_means": observed.tolist(),
            "affine_alpha": None,
            "affine_beta": None,
            "mean_residual_rms_gray": None,
            "mean_residual_max_abs_gray": None,
        }
    x = expected[finite]
    y = observed[finite]
    design = np.column_stack([x, np.ones_like(x)])
    alpha, beta = np.linalg.lstsq(design, y, rcond=None)[0]
    residual = y - (alpha * x + beta)
    return {
        "expected_frame_means": expected.tolist(),
        "observed_frame_means": observed.tolist(),
        "affine_alpha": float(alpha),
        "affine_beta": float(beta),
        "mean_residual_rms_gray": float(np.sqrt(np.mean(residual * residual))),
        "mean_residual_max_abs_gray": float(np.max(np.abs(residual))),
    }


def phase_contrast_check(
    manifest_path: Path,
    manifest: dict[str, Any],
    rectified_frames: list[np.ndarray],
    centers: np.ndarray,
    patch_size_px: int,
) -> dict[str, Any]:
    target = manifest.get("target", {})
    asset_frames = load_asset_frames(manifest_path, manifest)
    observed = phase_contrast_metrics(rectified_frames, centers, target, patch_size_px)
    expected = phase_contrast_metrics(asset_frames, centers, target, patch_size_px)
    observed_overall = observed.get("overall_median_amplitude")
    expected_overall = expected.get("overall_median_amplitude")
    axis_ratios = {}
    for axis, observed_value in observed.get("axis_median_amplitude", {}).items():
        expected_value = expected.get("axis_median_amplitude", {}).get(axis)
        axis_ratios[axis] = safe_ratio(observed_value, expected_value)
    return {
        "method": "phase_patch_amplitude_ratio",
        "observed": observed,
        "expected_asset": expected,
        "median_contrast_ratio": safe_ratio(observed_overall, expected_overall),
        "axis_contrast_ratios": axis_ratios,
        "axis_balance_ratio": axis_balance_ratio(observed.get("axis_median_amplitude", {})),
    }


def load_asset_frames(manifest_path: Path, manifest: dict[str, Any]) -> list[np.ndarray]:
    frames = []
    for frame_record in manifest.get("frames", []):
        path = manifest_path.parent / str(frame_record.get("path", ""))
        frame = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if frame is not None:
            frames.append(frame)
    return frames


def phase_contrast_metrics(
    frames: list[np.ndarray],
    centers: np.ndarray,
    target: dict[str, Any],
    patch_size_px: int,
) -> dict[str, Any]:
    pattern = str(target.get("active_pattern", ""))
    phase_steps = int(target.get("phase_steps", 0))
    axis_frames = phase_axis_frames(frames, pattern, phase_steps)
    if not axis_frames or len(centers) == 0:
        return {
            "valid": False,
            "axes": [],
            "patches": 0,
            "overall_median_amplitude": None,
            "axis_median_amplitude": {},
        }
    axis_values: dict[str, list[float]] = {axis: [] for axis in axis_frames}
    for center in centers:
        for axis, group in axis_frames.items():
            patch_group = crop_patch_group(group, center, patch_size_px)
            if patch_group is None:
                continue
            amplitude = phase_amplitude(patch_group)
            if amplitude.size == 0:
                continue
            axis_values[axis].append(float(np.median(amplitude)))
    axis_medians = {
        axis: float(np.median(np.asarray(values, dtype=np.float64)))
        for axis, values in axis_values.items()
        if values
    }
    all_values = [value for values in axis_values.values() for value in values]
    return {
        "valid": bool(axis_medians),
        "axes": sorted(axis_frames),
        "patches": int(sum(len(values) for values in axis_values.values())),
        "overall_median_amplitude": float(np.median(np.asarray(all_values, dtype=np.float64))) if all_values else None,
        "axis_median_amplitude": axis_medians,
    }


def phase_axis_frames(
    frames: list[np.ndarray],
    pattern: str,
    phase_steps: int,
) -> dict[str, list[np.ndarray]]:
    return phase_axis_groups(frames, pattern, phase_steps)


def crop_patch_group(
    frames: list[np.ndarray],
    center: np.ndarray,
    patch_size_px: int,
) -> list[np.ndarray] | None:
    if not frames:
        return None
    height, width = frames[0].shape[:2]
    if any(frame.shape[:2] != (height, width) for frame in frames):
        return None
    half = patch_size_px // 2
    x0 = int(round(float(center[0]))) - half
    y0 = int(round(float(center[1]))) - half
    x1 = x0 + patch_size_px
    y1 = y0 + patch_size_px
    if x0 < 0 or y0 < 0 or x1 > width or y1 > height:
        return None
    return [frame[y0:y1, x0:x1] for frame in frames]


def phase_amplitude(frames: list[np.ndarray]) -> np.ndarray:
    stack = np.stack([frame.astype(np.float64) / 255.0 for frame in frames], axis=0)
    phases = np.asarray([2.0 * np.pi * index / len(frames) for index in range(len(frames))])
    phasor = np.sum(stack * np.exp(-1j * phases)[:, None, None], axis=0) / max(len(frames), 1)
    return 2.0 * np.abs(phasor)


def axis_balance_ratio(axis_values: dict[str, float]) -> float | None:
    values = [float(value) for value in axis_values.values() if value is not None and np.isfinite(value)]
    if len(values) < 2:
        return 1.0 if values else None
    grouped = grouped_axis_balance_values(axis_values)
    if grouped:
        return min(grouped)
    minimum = min(values)
    maximum = max(values)
    if maximum <= 1e-12:
        return None
    return float(minimum / maximum)


def grouped_axis_balance_values(axis_values: dict[str, float]) -> list[float]:
    ratios = []
    for prefix in ("low", "high"):
        x_value = axis_values.get(f"{prefix}_x")
        y_value = axis_values.get(f"{prefix}_y")
        pair = [float(value) for value in (x_value, y_value) if value is not None and np.isfinite(value)]
        if len(pair) != 2:
            continue
        minimum = min(pair)
        maximum = max(pair)
        if maximum > 1e-12:
            ratios.append(float(minimum / maximum))
    return ratios


def safe_ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator <= 1e-12:
        return None
    return float(numerator / denominator)


def optional_ge(value: float | None, limit: float) -> bool:
    return value is not None and value >= limit


def failed_gate_checks(gate_checks: dict[str, bool]) -> list[str]:
    return [name for name, passed in gate_checks.items() if not passed]


def recommendations_for_failed_checks(failed_checks: list[str]) -> list[str]:
    actions: list[str] = []
    add_action_for = {
        "frame_count_match": "Capture exactly the manifest phase-frame count, with no missing or extra display steps.",
        "capture_dimensions_consistent": "Keep all captured phase frames from the same camera at one resolution.",
        "rectification_available": "Provide valid image_corners or use the corner proposer before validating the sequence.",
        "rectified_dimensions_match": "Check image_corners order: top-left, top-right, bottom-right, bottom-left.",
        "rectified_clip_fraction_within_limit": "Reduce exposure/screen brightness or avoid glare so rectified frames are not clipped.",
        "mean_sequence_residual_within_limit": "Check frame ordering and disable auto-exposure/auto-brightness across the phase sequence.",
        "phase_contrast_ratio_within_limit": "Improve focus, screen contrast, exposure, or reduce glare/moire before recapturing.",
        "phase_axis_balance_within_limit": "For fringe_xy, confirm both x and y phase groups were captured in the correct order.",
        "decode_has_no_failures": "Inspect rectified_overlay.png and recapture or correct corners for failed control-point patches.",
        "decode_rms_within_limit": "Improve image_corners, focus, and exposure until phase self-decode RMS is below the gate.",
        "decode_p95_within_limit": "Look for local glare, blur, clipping, or bad corners causing high-tail decode errors.",
    }
    for check in failed_checks:
        action = add_action_for.get(check)
        if action and action not in actions:
            actions.append(action)
    if not actions and failed_checks:
        actions.append("Inspect gate_checks and rectified_overlay.png before accepting this capture view.")
    return actions


def write_rectified_overlay(path: Path, rectified_frames: list[np.ndarray], report: dict[str, Any]) -> None:
    if not rectified_frames:
        return
    overlay = cv2.cvtColor(rectified_frames[0], cv2.COLOR_GRAY2BGR)
    for sample in report["decode"]["samples"]:
        truth = np.asarray(sample["truth_px"], dtype=np.float64)
        cv2.circle(overlay, (int(round(truth[0])), int(round(truth[1]))), 4, (0, 200, 0), 1)
        if sample["estimate_px"] is None:
            continue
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
    decode = report["decode"]
    original = report["original_frame_checks"]
    rectified = report["rectified_frame_checks"]
    mean_check = report["mean_sequence_check"]
    phase_contrast = report["phase_contrast_check"]
    lines = [
        "# Phase Capture Sequence Validation",
        "",
        f"- status: {report['status']}",
        f"- accepted: {report['accepted']}",
        f"- path source: {report['path_source']}",
        f"- active pattern: {target.get('active_pattern')}",
        f"- captured frames: {original['observed_frame_count']} / expected {original['expected_frame_count']}",
        f"- rectified frames: {rectified['observed_frame_count']} / expected {rectified['expected_frame_count']}",
        f"- corner source: {report['rectification']['corner_source']}",
        f"- decode successes: {decode['successes']} / {decode['control_points']}",
        f"- decode RMS: {format_optional(decode['center_rms_px'])} px",
        f"- decode p95: {format_optional(decode['center_p95_px'])} px",
        f"- rectified max clipping fraction: {format_optional(rectified['max_zero_or_saturated_fraction'])}",
        f"- frame mean residual RMS: {format_optional(mean_check['mean_residual_rms_gray'])} gray levels",
        f"- phase contrast ratio: {format_optional(phase_contrast['median_contrast_ratio'])}",
        f"- phase axis balance: {format_optional(phase_contrast['axis_balance_ratio'])}",
        "",
        "## Gate Checks",
        "",
        "| check | pass |",
        "|---|---:|",
    ]
    for name, value in report["gate_checks"].items():
        lines.append(f"| {name} | {value} |")
    if report.get("failed_gate_checks"):
        lines.extend(["", "## Failed Gate Checks", ""])
        lines.extend(f"- {name}" for name in report["failed_gate_checks"])
    if report.get("recommended_actions"):
        lines.extend(["", "## Recommended Actions", ""])
        lines.extend(f"- {item}" for item in report["recommended_actions"])
    lines.extend(
        [
            "",
            "## Rectified Frame Stats",
            "",
            "| frame | path | size | min | mean | max | clip frac |",
            "|---:|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in rectified["frames"]:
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
    lines.extend(
        [
            "",
            "## Phase Contrast",
            "",
            "| axis | observed amplitude | expected asset amplitude | contrast ratio |",
            "|---|---:|---:|---:|",
        ]
    )
    observed_axes = phase_contrast["observed"].get("axis_median_amplitude", {})
    expected_axes = phase_contrast["expected_asset"].get("axis_median_amplitude", {})
    ratio_axes = phase_contrast.get("axis_contrast_ratios", {})
    for axis in sorted(set(observed_axes) | set(expected_axes) | set(ratio_axes)):
        lines.append(
            "| "
            + " | ".join(
                [
                    axis,
                    format_optional(observed_axes.get(axis)),
                    format_optional(expected_axes.get(axis)),
                    format_optional(ratio_axes.get(axis)),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append(
        "Interpretation: this validates a captured phase-frame sequence before it enters calibration; passing it does not prove the final camera calibration is accurate."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
