from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import numpy as np

from tennisbotcv.calibration.models import ArtifactStatus, json_ready, utc_now_iso
from tennisbotcv.calibration.workflows.phase_capture_batch import DEFAULT_LIMITS, sanitize_view_name
from tennisbotcv.calibration.workflows.phase_capture_corners import (
    propose_corners,
    write_overlay,
    write_summary as write_corner_summary,
)
from tennisbotcv.calibration.workflows.phase_capture_sequence import (
    IMAGE_EXTENSIONS,
    load_asset_frames,
    load_capture_frames,
    target_plane_corners,
    validate_capture_sequence,
)
from tennisbotcv.calibration.targets.phase_assets import load_manifest


@dataclass(frozen=True)
class PhaseCaptureBatchBuildLimits:
    min_views: int
    min_pairs: int
    view_glob: str
    min_area_fraction: float
    max_area_fraction: float
    refine_corners: bool
    phase_correction: bool
    batch_preview: bool
    patch_size_px: int
    refine_stride: int
    refine_radius_px: float

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseCaptureBatchCameraSummary:
    camera: str
    root: str
    batch_manifest: str
    discovered_views: int
    ready_views: int
    ready_view_names: list[str]
    rejected_views: int
    views: list[dict[str, Any]]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseCaptureBatchBuildReport:
    created_at: str
    status: ArtifactStatus
    accepted: bool
    manifest_path: str
    session_plan: dict[str, Any] | None
    limits: PhaseCaptureBatchBuildLimits
    left: PhaseCaptureBatchCameraSummary
    right: PhaseCaptureBatchCameraSummary
    paired_ready_views: list[str]
    paired_ready_count: int
    failures: list[str]
    recommended_actions: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseCaptureViewProposalReport:
    created_at: str
    status: ArtifactStatus
    accepted: bool
    manifest_path: str
    path_source: str
    frames: list[dict[str, Any]]
    proposal: dict[str, Any]
    batch_gate_preview: dict[str, Any]
    warnings: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def build_batches(args: Any, output_dir: Path) -> dict[str, Any]:
    manifest_path = Path(args.manifest).resolve()
    manifest = load_manifest(manifest_path)
    asset_frames = load_asset_frames(manifest_path, manifest)
    target_corners = target_plane_corners(manifest)
    session_plan = load_session_plan(Path(args.left_root), Path(args.right_root))
    left = build_camera_batch(
        camera="left",
        root=Path(args.left_root),
        batch_output=Path(args.left_batch_output) if args.left_batch_output else Path(args.left_root) / "phase_capture_batch.json",
        output_dir=output_dir / "left",
        manifest_path=manifest_path,
        manifest=manifest,
        asset_frames=asset_frames,
        target_corners=target_corners,
        session_plan=session_plan,
        args=args,
    )
    right = build_camera_batch(
        camera="right",
        root=Path(args.right_root),
        batch_output=Path(args.right_batch_output) if args.right_batch_output else Path(args.right_root) / "phase_capture_batch.json",
        output_dir=output_dir / "right",
        manifest_path=manifest_path,
        manifest=manifest,
        asset_frames=asset_frames,
        target_corners=target_corners,
        session_plan=session_plan,
        args=args,
    )
    paired = sorted(set(left.ready_view_names) & set(right.ready_view_names))
    failures = []
    if left.ready_views < int(args.min_views):
        failures.append(f"left ready views {left.ready_views} < min_views {args.min_views}")
    if right.ready_views < int(args.min_views):
        failures.append(f"right ready views {right.ready_views} < min_views {args.min_views}")
    if len(paired) < int(args.min_pairs):
        failures.append(f"paired ready views {len(paired)} < min_pairs {args.min_pairs}")
    accepted = not failures
    draft = PhaseCaptureBatchBuildReport(
        created_at=utc_now_iso(),
        status=ArtifactStatus.READY if accepted else ArtifactStatus.BLOCKED,
        accepted=accepted,
        manifest_path=str(manifest_path),
        session_plan=session_plan_report(session_plan),
        limits=PhaseCaptureBatchBuildLimits(
            min_views=int(args.min_views),
            min_pairs=int(args.min_pairs),
            view_glob=args.view_glob,
            min_area_fraction=float(args.min_area_fraction),
            max_area_fraction=float(args.max_area_fraction),
            refine_corners=not args.no_refine_corners,
            phase_correction=not args.no_phase_correction,
            batch_preview=not args.skip_batch_preview,
            patch_size_px=int(args.patch_size),
            refine_stride=int(args.refine_stride),
            refine_radius_px=float(args.refine_radius),
        ),
        left=left,
        right=right,
        paired_ready_views=paired,
        paired_ready_count=len(paired),
        failures=failures,
        recommended_actions=[],
    )
    return PhaseCaptureBatchBuildReport(
        created_at=draft.created_at,
        status=draft.status,
        accepted=draft.accepted,
        manifest_path=draft.manifest_path,
        session_plan=draft.session_plan,
        limits=draft.limits,
        left=draft.left,
        right=draft.right,
        paired_ready_views=draft.paired_ready_views,
        paired_ready_count=draft.paired_ready_count,
        failures=draft.failures,
        recommended_actions=batch_build_recommended_actions(draft.to_json_dict()),
    ).to_json_dict()


def build_camera_batch(
    camera: str,
    root: Path,
    batch_output: Path,
    output_dir: Path,
    manifest_path: Path,
    manifest: dict[str, Any],
    asset_frames: list[np.ndarray],
    target_corners: np.ndarray,
    session_plan: dict[str, Any] | None,
    args: argparse.Namespace,
) -> PhaseCaptureBatchCameraSummary:
    root = root.resolve()
    batch_output = batch_output.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    views = []
    rows = []
    rejected = []
    for view_dir in discover_view_dirs(root, args.view_glob):
        view_name = sanitize_view_name(view_dir.name)
        view_output = output_dir / view_name
        view_output.mkdir(parents=True, exist_ok=True)
        report, proposal_row = propose_view(
            view_dir=view_dir,
            view_name=view_name,
            manifest_path=manifest_path,
            manifest=manifest,
            asset_frames=asset_frames,
            target_corners=target_corners,
            args=args,
        )
        write_overlay(view_output / "corner_overlay.png", report["loaded_frames"], report["proposal"])
        report_for_disk = {key: value for key, value in report.items() if key != "loaded_frames"}
        (view_output / "result.json").write_text(json.dumps(report_for_disk, indent=2), encoding="utf-8")
        write_corner_summary(view_output / "summary.md", report_for_disk)
        proposal_row["result_path"] = str(view_output / "result.json")
        planned_metadata = planned_view_metadata(session_plan, view_name)
        proposal_row.update(planned_metadata)
        rows.append(proposal_row)
        if report["accepted"]:
            view_record = {
                "name": view_name,
                "frames_dir": manifest_path_for_batch(view_dir, batch_output.parent),
                "image_corners": report["proposal"]["corners_px"],
            }
            view_record.update(planned_metadata)
            views.append(view_record)
        else:
            rejected.append(proposal_row)
    batch_output.parent.mkdir(parents=True, exist_ok=True)
    batch_payload = {
        "target_manifest": manifest_path_for_batch(manifest_path, batch_output.parent),
        "views": views,
    }
    if session_plan:
        batch_payload["capture_plan"] = manifest_path_for_batch(Path(session_plan["path"]), batch_output.parent)
        if session_plan.get("coverage_guidance"):
            batch_payload["coverage_guidance"] = session_plan["coverage_guidance"]
    batch_output.write_text(json.dumps(batch_payload, indent=2) + "\n", encoding="utf-8")
    return PhaseCaptureBatchCameraSummary(
        camera=camera,
        root=str(root),
        batch_manifest=str(batch_output),
        discovered_views=len(rows),
        ready_views=len(views),
        ready_view_names=[view["name"] for view in views],
        rejected_views=len(rejected),
        views=rows,
    )


def load_session_plan(left_root: Path, right_root: Path) -> dict[str, Any] | None:
    for path in session_plan_candidates(left_root, right_root):
        if not path.exists():
            continue
        try:
            plan = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        return {
            "path": str(path.resolve()),
            "coverage_guidance": plan.get("coverage_guidance", {}),
            "views_by_name": {
                sanitize_view_name(str(view.get("name"))): view
                for view in plan.get("views", [])
                if view.get("name")
            },
        }
    return None


def session_plan_candidates(left_root: Path, right_root: Path) -> list[Path]:
    candidates = []
    for root in (left_root, right_root):
        root = root.resolve()
        candidates.extend([root / "capture_plan.json", root.parent / "capture_plan.json"])
    return dedupe_paths(candidates)


def dedupe_paths(paths: list[Path]) -> list[Path]:
    deduped = []
    seen = set()
    for path in paths:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(path)
    return deduped


def session_plan_report(session_plan: dict[str, Any] | None) -> dict[str, Any] | None:
    if not session_plan:
        return None
    return {
        "path": session_plan.get("path"),
        "view_count": len(session_plan.get("views_by_name", {})),
        "coverage_guidance": session_plan.get("coverage_guidance", {}),
    }


def planned_view_metadata(session_plan: dict[str, Any] | None, view_name: str) -> dict[str, Any]:
    if not session_plan:
        return {}
    view = session_plan.get("views_by_name", {}).get(view_name)
    if not view:
        return {}
    metadata: dict[str, Any] = {}
    for key in (
        "pose",
        "coverage_role",
        "target_center_norm",
        "target_area_fraction",
        "target_tolerance",
    ):
        if key in view:
            metadata[key] = view[key]
    return metadata


def discover_view_dirs(root: Path, view_glob: str) -> list[Path]:
    if not root.exists():
        return []
    return sorted(path for path in root.glob(view_glob) if path.is_dir())


def propose_view(
    view_dir: Path,
    view_name: str,
    manifest_path: Path,
    manifest: dict[str, Any],
    asset_frames: list[np.ndarray],
    target_corners: np.ndarray,
    args: argparse.Namespace,
) -> tuple[dict[str, Any], dict[str, Any]]:
    frame_paths = frame_paths_for_dir(view_dir)
    frames, frame_rows, warnings = load_capture_frames(frame_paths)
    proposal = propose_corners(
        manifest=manifest,
        frames=frames,
        reference_frames=asset_frames,
        target_corners=target_corners,
        min_area_fraction=float(args.min_area_fraction),
        max_area_fraction=float(args.max_area_fraction),
        refine_corners=not args.no_refine_corners,
        phase_correction=not args.no_phase_correction,
        patch_size_px=int(args.patch_size),
        refine_stride=int(args.refine_stride),
        refine_radius_px=float(args.refine_radius),
    )
    batch_preview = preview_batch_gate(
        enabled=not args.skip_batch_preview,
        proposal=proposal,
        manifest_path=manifest_path,
        manifest=manifest,
        view_dir=view_dir,
    )
    accepted = bool(proposal.get("accepted")) and bool(batch_preview.get("accepted", True))
    report_for_disk = PhaseCaptureViewProposalReport(
        created_at=utc_now_iso(),
        status=ArtifactStatus.READY if accepted else ArtifactStatus.BLOCKED,
        accepted=accepted,
        manifest_path=str(manifest_path),
        path_source=f"dir:{view_dir}",
        frames=frame_rows,
        proposal=proposal,
        batch_gate_preview=batch_preview,
        warnings=warnings,
    ).to_json_dict()
    report = {**report_for_disk, "loaded_frames": frames}
    preview_failed = [
        name
        for name, passed in batch_preview.get("gate_checks", {}).items()
        if not passed
    ]
    proposal_row = {
        "name": view_name,
        "frames_dir": str(view_dir),
        "status": report["status"],
        "accepted": accepted,
        "method": proposal.get("method"),
        "reason": proposal.get("reason") or batch_preview.get("reason"),
        "active_area_fraction": proposal.get("active_area_fraction"),
        "phase_decode_rms_after": proposal.get("phase_decode_refinement", {}).get("decode_rms_after"),
        "preview_accepted": batch_preview.get("accepted"),
        "preview_decode_rms_px": batch_preview.get("decode", {}).get("center_rms_px"),
        "preview_decode_p95_px": batch_preview.get("decode", {}).get("center_p95_px"),
        "preview_failed_checks": preview_failed,
        "preview_recommended_actions": batch_preview.get("recommended_actions", []),
        "image_corners_arg": proposal.get("image_corners_arg"),
        "frame_count": len(frame_paths),
        "warnings": warnings,
    }
    return report, proposal_row


def batch_build_recommended_actions(report: dict[str, Any]) -> list[str]:
    if report.get("accepted"):
        return []
    limits = report.get("limits", {})
    actions: list[str] = []
    min_views = int(limits.get("min_views") or 0)
    min_pairs = int(limits.get("min_pairs") or 0)
    for side in ("left", "right"):
        camera = report.get(side, {})
        ready = int(camera.get("ready_views") or 0)
        if min_views and ready < min_views:
            actions.append(f"Fix rejected {side} views or capture more {side} views until ready_views >= {min_views}.")
    paired = int(report.get("paired_ready_count") or 0)
    if min_pairs and paired < min_pairs:
        actions.append(f"Add/fix same-name left/right views until paired_ready_views >= {min_pairs}.")
    actions.extend(unpaired_ready_view_actions(report))
    actions.extend(rejected_view_actions(report, limit=10))
    if not actions:
        actions.append("Inspect generated corner_overlay.png files, fix rejected views, and rerun `calibration_cli.py capture build-batches`.")
    return dedupe_strings(actions)[:14]


def unpaired_ready_view_actions(report: dict[str, Any]) -> list[str]:
    left_ready = set(report.get("left", {}).get("ready_view_names", []))
    right_ready = set(report.get("right", {}).get("ready_view_names", []))
    actions = []
    left_only = sorted(left_ready - right_ready)
    right_only = sorted(right_ready - left_ready)
    if left_only:
        actions.append("Capture or fix matching right-side views for batch build: " + ", ".join(left_only) + ".")
    if right_only:
        actions.append("Capture or fix matching left-side views for batch build: " + ", ".join(right_only) + ".")
    return actions


def rejected_view_actions(report: dict[str, Any], limit: int) -> list[str]:
    actions = []
    for side in ("left", "right"):
        for row in report.get(side, {}).get("views", []):
            if row.get("accepted"):
                continue
            actions.extend(view_recommended_actions(side, row))
            if len(actions) >= limit:
                return actions
    return actions


def view_recommended_actions(side: str, row: dict[str, Any]) -> list[str]:
    prefix = f"{side}/{row.get('name')}"
    actions = []
    frame_count = int(row.get("frame_count") or 0)
    if frame_count <= 0:
        actions.append(f"Capture manifest phase frames in {prefix}; no image files were found.")
    reason = str(row.get("reason") or "")
    if "corner proposal did not produce usable image_corners" in reason:
        actions.append(f"Inspect {prefix}/corner_overlay.png and rerun corner proposal or manually correct image_corners.")
    elif reason:
        actions.append(f"Fix {prefix}: {reason}.")
    failed_checks = row.get("preview_failed_checks", [])
    if failed_checks:
        actions.append(
            f"Fix capture-gate preview checks for {prefix}: " + ", ".join(str(item) for item in failed_checks) + "."
        )
    actions.extend(f"{prefix}: {item}" for item in row.get("preview_recommended_actions", []))
    if row.get("active_area_fraction") is not None and row.get("active_area_fraction") < 0.02:
        actions.append(f"Move the target closer or correct the detected active area for {prefix}.")
    return actions or [f"Inspect {prefix}/result.json and corner_overlay.png, then rerun batch build."]


def dedupe_strings(items: list[Any]) -> list[str]:
    deduped = []
    seen = set()
    for item in items:
        text = str(item)
        if not text or text in seen:
            continue
        seen.add(text)
        deduped.append(text)
    return deduped


def preview_batch_gate(
    enabled: bool,
    proposal: dict[str, Any],
    manifest_path: Path,
    manifest: dict[str, Any],
    view_dir: Path,
) -> dict[str, Any]:
    if not enabled:
        return {"enabled": False, "accepted": True}
    if not proposal.get("accepted") or not proposal.get("image_corners_arg"):
        return {
            "enabled": True,
            "accepted": False,
            "reason": "corner proposal did not produce usable image_corners",
        }
    preview, _ = validate_capture_sequence(
        manifest_path=manifest_path,
        manifest=manifest,
        capture_glob="",
        frames_dir=view_dir,
        image_corners_arg=str(proposal["image_corners_arg"]),
        patch_size_px=DEFAULT_LIMITS["patch_size_px"],
        max_decode_rms_px=DEFAULT_LIMITS["max_decode_rms_px"],
        max_decode_p95_px=DEFAULT_LIMITS["max_decode_p95_px"],
        max_clip_fraction=DEFAULT_LIMITS["max_clip_fraction"],
        max_mean_residual_gray=DEFAULT_LIMITS["max_mean_residual_gray"],
        min_phase_contrast_ratio=DEFAULT_LIMITS["min_phase_contrast_ratio"],
        min_phase_axis_balance=DEFAULT_LIMITS["min_phase_axis_balance"],
    )
    preview["enabled"] = True
    return preview


def frame_paths_for_dir(view_dir: Path) -> list[Path]:
    paths: list[Path] = []
    for extension in IMAGE_EXTENSIONS:
        paths.extend(sorted(view_dir.glob(extension)))
    return sorted(set(paths))


def manifest_path_for_batch(path: Path, batch_dir: Path) -> str:
    resolved_path = path.resolve()
    resolved_base = batch_dir.resolve()
    try:
        return str(resolved_path.relative_to(resolved_base))
    except ValueError:
        return str(resolved_path)


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Phase Capture Batch Build",
        "",
        f"- status: {report['status']}",
        f"- accepted: {report['accepted']}",
        f"- paired ready views: {report['paired_ready_count']}",
        f"- left ready views: {report['left']['ready_views']} / {report['left']['discovered_views']}",
        f"- right ready views: {report['right']['ready_views']} / {report['right']['discovered_views']}",
        f"- left batch: {report['left']['batch_manifest']}",
        f"- right batch: {report['right']['batch_manifest']}",
        "",
        "## Views",
        "",
        "| camera | view | status | frames | active area | preview RMS | corners |",
        "|---|---|---|---:|---:|---:|---|",
    ]
    for side in ("left", "right"):
        for view in report[side]["views"]:
            lines.append(
                "| "
                + " | ".join(
                    [
                        side,
                        view["name"],
                        view["status"],
                        str(view["frame_count"]),
                        format_optional(view.get("active_area_fraction")),
                        format_optional(view.get("preview_decode_rms_px")),
                        "`" + str(view.get("image_corners_arg") or "") + "`",
                    ]
                )
                + " |"
            )
    if report["failures"]:
        lines.extend(["", "## Failures", ""])
        for item in report["failures"]:
            lines.append(f"- {item}")
    if report.get("recommended_actions"):
        lines.extend(["", "## Recommended Actions", ""])
        lines.extend(f"- {item}" for item in report["recommended_actions"])
    lines.append("")
    lines.append(
        "Interpretation: this builds route-ready batch manifests from raw capture folders. Review each corner_overlay.png before trusting a generated batch for real calibration."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: Any) -> str:
    if value is None:
        return "nan"
    return f"{float(value):.6f}"
