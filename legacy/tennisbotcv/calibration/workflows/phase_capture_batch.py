from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from tennisbotcv.calibration.models import ArtifactStatus, json_ready, utc_now_iso
from tennisbotcv.calibration.workflows.phase_capture_sequence import PhaseCaptureValidationLimits
from tennisbotcv.calibration.workflows.phase_capture_sequence import (
    validate_capture_sequence,
    write_rectified_overlay,
    write_summary as write_sequence_summary,
)
from tennisbotcv.calibration.targets.phase_assets import load_manifest


DEFAULT_LIMITS = {
    "patch_size_px": 48,
    "max_decode_rms_px": 0.10,
    "max_decode_p95_px": 0.20,
    "max_clip_fraction": 0.02,
    "max_mean_residual_gray": 6.0,
    "min_phase_contrast_ratio": 0.45,
    "min_phase_axis_balance": 0.92,
}


@dataclass(frozen=True)
class PhaseCaptureBatchViewSummary:
    name: str
    status: str | None
    accepted: bool
    result_path: str
    path_source: str | None
    corner_source: str | None
    decode_rms_px: float | None
    decode_p95_px: float | None
    phase_contrast_ratio: float | None
    phase_axis_balance: float | None
    failed_checks: list[str]
    recommended_actions: list[str]
    warnings: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseCaptureBatchValidationReport:
    created_at: str
    status: ArtifactStatus
    accepted: bool
    batch_manifest: str
    target_manifest: str
    limits: PhaseCaptureValidationLimits
    views: list[PhaseCaptureBatchViewSummary]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def load_batch(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Missing batch manifest: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def write_batch_template(path: Path, target_manifest: str, frames_root: str, view_count: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    views = []
    for index in range(max(1, int(view_count))):
        view_name = f"view{index + 1:03d}"
        views.append(
            {
                "name": view_name,
                "frames_dir": f"{frames_root}/{view_name}",
                "image_corners": [
                    [0.0, 0.0],
                    [0.0, 0.0],
                    [0.0, 0.0],
                    [0.0, 0.0],
                ],
            }
        )
    template = {
        "target_manifest": target_manifest,
        "views": views,
    }
    path.write_text(json.dumps(template, indent=2) + "\n", encoding="utf-8")


def validate_batch(batch_path: Path, batch: dict[str, Any], output_root: Path) -> dict[str, Any]:
    base_dir = batch_path.parent
    manifest_path = resolve_path(batch.get("target_manifest", ""), base_dir)
    manifest = load_manifest(manifest_path)
    limits = resolved_limits(batch.get("limits", {}))
    view_results = []
    for index, view in enumerate(batch.get("views", [])):
        view_name = sanitize_view_name(str(view.get("name") or f"view{index + 1:03d}"))
        view_dir = output_root / view_name
        view_dir.mkdir(parents=True, exist_ok=True)
        capture_glob, frames_dir = resolve_view_paths(view, base_dir)
        report, rectified_frames = validate_capture_sequence(
            manifest_path=manifest_path,
            manifest=manifest,
            capture_glob=capture_glob,
            frames_dir=frames_dir,
            image_corners_arg=format_image_corners(view.get("image_corners", "")),
            patch_size_px=limits["patch_size_px"],
            max_decode_rms_px=limits["max_decode_rms_px"],
            max_decode_p95_px=limits["max_decode_p95_px"],
            max_clip_fraction=limits["max_clip_fraction"],
            max_mean_residual_gray=limits["max_mean_residual_gray"],
            min_phase_contrast_ratio=limits["min_phase_contrast_ratio"],
            min_phase_axis_balance=limits["min_phase_axis_balance"],
        )
        write_rectified_overlay(view_dir / "rectified_overlay.png", rectified_frames, report)
        (view_dir / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        write_sequence_summary(view_dir / "summary.md", report)
        view_results.append(summarize_view(view_name, view_dir / "result.json", report))
    accepted = bool(view_results) and all(view.accepted for view in view_results)
    return PhaseCaptureBatchValidationReport(
        created_at=utc_now_iso(),
        status=ArtifactStatus.READY if accepted else ArtifactStatus.BLOCKED,
        accepted=accepted,
        batch_manifest=str(batch_path),
        target_manifest=str(manifest_path),
        limits=PhaseCaptureValidationLimits(**limits),
        views=view_results,
    ).to_json_dict()


def resolve_path(value: str, base_dir: Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    batch_relative = base_dir / path
    return batch_relative if batch_relative.exists() else path


def resolved_limits(overrides: dict[str, Any]) -> dict[str, Any]:
    limits = dict(DEFAULT_LIMITS)
    for key, value in overrides.items():
        if key not in limits:
            raise ValueError(f"Unknown limit in batch manifest: {key}")
        limits[key] = value
    limits["patch_size_px"] = int(limits["patch_size_px"])
    for key in limits:
        if key != "patch_size_px":
            limits[key] = float(limits[key])
    return limits


def resolve_view_paths(view: dict[str, Any], base_dir: Path) -> tuple[str, Path | None]:
    capture_glob = str(view.get("capture_glob", ""))
    frames_dir_value = str(view.get("frames_dir", ""))
    if capture_glob and frames_dir_value:
        raise ValueError(f"View {view.get('name')} cannot use both capture_glob and frames_dir")
    if capture_glob:
        glob_path = Path(capture_glob)
        if glob_path.is_absolute():
            return capture_glob, None
        return str(base_dir / glob_path), None
    if frames_dir_value:
        return "", resolve_path(frames_dir_value, base_dir)
    raise ValueError(f"View {view.get('name')} must provide capture_glob or frames_dir")


def format_image_corners(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if not isinstance(value, list) or len(value) != 4:
        raise ValueError("image_corners must be a string or a list of four [x, y] pairs")
    pairs = []
    for pair in value:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("image_corners must contain [x, y] pairs")
        pairs.append(f"{float(pair[0])},{float(pair[1])}")
    return ";".join(pairs)


def sanitize_view_name(name: str) -> str:
    clean = "".join(character if character.isalnum() or character in {"-", "_"} else "_" for character in name)
    return clean.strip("_") or "view"


def summarize_view(name: str, result_path: Path, report: dict[str, Any]) -> PhaseCaptureBatchViewSummary:
    failed_checks = report.get("failed_gate_checks")
    if failed_checks is None:
        failed_checks = [key for key, value in report.get("gate_checks", {}).items() if not value]
    phase_contrast = report.get("phase_contrast_check", {})
    return PhaseCaptureBatchViewSummary(
        name=name,
        status=report.get("status"),
        accepted=bool(report.get("accepted")),
        result_path=str(result_path),
        path_source=report.get("path_source"),
        corner_source=report.get("rectification", {}).get("corner_source"),
        decode_rms_px=report.get("decode", {}).get("center_rms_px"),
        decode_p95_px=report.get("decode", {}).get("center_p95_px"),
        phase_contrast_ratio=phase_contrast.get("median_contrast_ratio"),
        phase_axis_balance=phase_contrast.get("axis_balance_ratio"),
        failed_checks=failed_checks,
        recommended_actions=report.get("recommended_actions", []),
        warnings=report.get("warnings", []),
    )


def write_batch_summary(path: Path, result: dict[str, Any]) -> None:
    lines = [
        "# Phase Capture Batch Validation",
        "",
        f"- status: {result['status']}",
        f"- accepted: {result['accepted']}",
        f"- views: {len(result['views'])}",
        f"- target manifest: {result['target_manifest']}",
        "",
        "| view | accepted | path source | decode RMS | decode p95 | contrast | axis balance | failed checks |",
        "|---|---:|---|---:|---:|---:|---:|---|",
    ]
    for view in result["views"]:
        lines.append(
            "| "
            + " | ".join(
                [
                    view["name"],
                    str(view["accepted"]),
                    str(view.get("path_source")),
                    format_optional(view.get("decode_rms_px")),
                    format_optional(view.get("decode_p95_px")),
                    format_optional(view.get("phase_contrast_ratio")),
                    format_optional(view.get("phase_axis_balance")),
                    ", ".join(view.get("failed_checks", [])),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append(
        "Interpretation: every accepted view is written as a scorecard-discoverable "
        "`phase_capture_sequences/<view>/result.json` capture gate."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: Any) -> str:
    if value is None:
        return "nan"
    return f"{float(value):.6f}"
