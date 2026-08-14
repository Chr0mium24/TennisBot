from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.models import ArtifactStatus, json_ready, utc_now_iso


DEFAULT_MANIFEST = "runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}


@dataclass(frozen=True)
class PhaseSessionAuditLimits:
    min_views: int
    min_pairs: int
    view_glob: str
    min_frame_dynamic_range: float
    max_sequence_mean_residual: float
    min_sequence_mean_correlation: float

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseSessionAuditReport:
    created_at: str
    status: ArtifactStatus
    accepted: bool
    session_dir: str
    manifest_path: str
    expected_files: list[str]
    planned_view_names: list[str]
    limits: PhaseSessionAuditLimits
    left: dict[str, Any]
    right: dict[str, Any]
    paired_ready_views: list[str]
    paired_ready_count: int
    capture_progress: dict[str, Any]
    failures: list[str]
    warnings: list[str]
    recommended_actions: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def build_audit_report(
    session_dir: Path,
    manifest_path: Path,
    min_views: int,
    min_pairs: int,
    view_glob: str,
    min_frame_dynamic_range: float,
    max_sequence_mean_residual: float,
    min_sequence_mean_correlation: float,
) -> dict[str, Any]:
    expected_files, expected_means = expected_frame_signature(manifest_path)
    planned_names = planned_view_names(session_dir)
    left = inspect_camera(
        "left",
        session_dir / "left",
        expected_files,
        expected_means,
        planned_names,
        view_glob,
        min_frame_dynamic_range,
        max_sequence_mean_residual,
        min_sequence_mean_correlation,
    )
    right = inspect_camera(
        "right",
        session_dir / "right",
        expected_files,
        expected_means,
        planned_names,
        view_glob,
        min_frame_dynamic_range,
        max_sequence_mean_residual,
        min_sequence_mean_correlation,
    )
    paired_ready = sorted(set(left["ready_view_names"]) & set(right["ready_view_names"]))
    progress = capture_progress(
        planned_names=planned_names,
        left=left,
        right=right,
        paired_ready=paired_ready,
        min_views=min_views,
        min_pairs=min_pairs,
    )
    failures = []
    if left["ready_views"] < min_views:
        failures.append(f"left ready views {left['ready_views']} < min_views {min_views}")
    if right["ready_views"] < min_views:
        failures.append(f"right ready views {right['ready_views']} < min_views {min_views}")
    if len(paired_ready) < min_pairs:
        failures.append(f"paired ready views {len(paired_ready)} < min_pairs {min_pairs}")
    warnings = left["warnings"] + right["warnings"]
    accepted = not failures
    draft = PhaseSessionAuditReport(
        created_at=utc_now_iso(),
        status=ArtifactStatus.READY if accepted else ArtifactStatus.BLOCKED,
        accepted=accepted,
        session_dir=str(session_dir),
        manifest_path=str(manifest_path),
        expected_files=expected_files,
        planned_view_names=planned_names,
        limits=PhaseSessionAuditLimits(
            min_views=int(min_views),
            min_pairs=int(min_pairs),
            view_glob=view_glob,
            min_frame_dynamic_range=float(min_frame_dynamic_range),
            max_sequence_mean_residual=float(max_sequence_mean_residual),
            min_sequence_mean_correlation=float(min_sequence_mean_correlation),
        ),
        left=left,
        right=right,
        paired_ready_views=paired_ready,
        paired_ready_count=len(paired_ready),
        capture_progress=progress,
        failures=failures,
        warnings=warnings,
        recommended_actions=[],
    )
    recommended_actions = session_recommended_actions(draft.to_json_dict())
    return PhaseSessionAuditReport(
        created_at=draft.created_at,
        status=draft.status,
        accepted=draft.accepted,
        session_dir=draft.session_dir,
        manifest_path=draft.manifest_path,
        expected_files=draft.expected_files,
        planned_view_names=draft.planned_view_names,
        limits=draft.limits,
        left=draft.left,
        right=draft.right,
        paired_ready_views=draft.paired_ready_views,
        paired_ready_count=draft.paired_ready_count,
        capture_progress=draft.capture_progress,
        failures=draft.failures,
        warnings=draft.warnings,
        recommended_actions=recommended_actions,
    ).to_json_dict()


def capture_progress(
    planned_names: list[str],
    left: dict[str, Any],
    right: dict[str, Any],
    paired_ready: list[str],
    min_views: int,
    min_pairs: int,
) -> dict[str, Any]:
    left_by_name = {view["name"]: view for view in left.get("views", [])}
    right_by_name = {view["name"]: view for view in right.get("views", [])}
    tracked_names = planned_names or sorted(set(left_by_name) | set(right_by_name))
    paired_ready_set = set(paired_ready)
    pair_rows = [
        pair_progress_row(name, left_by_name.get(name), right_by_name.get(name), name in paired_ready_set)
        for name in tracked_names
    ]
    incomplete = [row for row in pair_rows if row["pair_status"] != "ready"]
    left_ready = int(left.get("ready_views", 0))
    right_ready = int(right.get("ready_views", 0))
    paired_ready_count = len(paired_ready)
    left_ready_names = set(left.get("ready_view_names", []))
    right_ready_names = set(right.get("ready_view_names", []))
    return {
        "ready_for_batch_build": left_ready >= min_views and right_ready >= min_views and paired_ready_count >= min_pairs,
        "planned_view_count": len(planned_names),
        "tracked_view_count": len(tracked_names),
        "min_views": int(min_views),
        "min_pairs": int(min_pairs),
        "left_ready_views": left_ready,
        "right_ready_views": right_ready,
        "paired_ready_count": paired_ready_count,
        "remaining_left_views_needed": max(0, int(min_views) - left_ready),
        "remaining_right_views_needed": max(0, int(min_views) - right_ready),
        "remaining_pairs_needed": max(0, int(min_pairs) - paired_ready_count),
        "left_missing_planned_views": missing_planned_views(planned_names, left_by_name),
        "right_missing_planned_views": missing_planned_views(planned_names, right_by_name),
        "left_blocked_planned_views": blocked_planned_views(planned_names, left_by_name),
        "right_blocked_planned_views": blocked_planned_views(planned_names, right_by_name),
        "left_ready_unpaired_views": sorted(left_ready_names - right_ready_names),
        "right_ready_unpaired_views": sorted(right_ready_names - left_ready_names),
        "next_view_to_fix": incomplete[0] if incomplete else None,
        "pairs": pair_rows,
    }


def pair_progress_row(
    name: str,
    left_view: dict[str, Any] | None,
    right_view: dict[str, Any] | None,
    paired_ready: bool,
) -> dict[str, Any]:
    left_status = view_status(left_view)
    right_status = view_status(right_view)
    reasons = []
    if left_status != "ready":
        reasons.append(f"left:{view_reason(left_view)}")
    if right_status != "ready":
        reasons.append(f"right:{view_reason(right_view)}")
    return {
        "name": name,
        "pair_status": "ready" if paired_ready else "blocked",
        "left_status": left_status,
        "right_status": right_status,
        "left_exists": bool(left_view and left_view.get("exists")),
        "right_exists": bool(right_view and right_view.get("exists")),
        "left_match_mode": (left_view or {}).get("match_mode"),
        "right_match_mode": (right_view or {}).get("match_mode"),
        "reasons": reasons,
    }


def view_status(view: dict[str, Any] | None) -> str:
    if view is None or not view.get("exists"):
        return "missing"
    return str(view.get("status", "unknown"))


def view_reason(view: dict[str, Any] | None) -> str:
    if view is None or not view.get("exists"):
        return "missing view directory"
    if view.get("status") == "ready":
        return "ready"
    missing_count = len(view.get("missing_files", []))
    image_failures = len(view.get("image_quality", {}).get("failures", []))
    sequence_failures = len(view.get("sequence_signature", {}).get("failures", []))
    extra_count = len(view.get("extra_image_files", []))
    return (
        f"status={view.get('status')} missing={missing_count} "
        f"image_failures={image_failures} sequence_failures={sequence_failures} extra_images={extra_count}"
    )


def missing_planned_views(planned_names: list[str], by_name: dict[str, dict[str, Any]]) -> list[str]:
    return [name for name in planned_names if not by_name.get(name, {}).get("exists")]


def blocked_planned_views(planned_names: list[str], by_name: dict[str, dict[str, Any]]) -> list[str]:
    return [
        name
        for name in planned_names
        if by_name.get(name, {}).get("exists") and by_name.get(name, {}).get("status") != "ready"
    ]


def session_recommended_actions(report: dict[str, Any]) -> list[str]:
    if report.get("accepted"):
        return []
    progress = report.get("capture_progress", {})
    actions: list[str] = []
    remaining_pairs = int(progress.get("remaining_pairs_needed") or 0)
    if remaining_pairs > 0:
        actions.append(f"Capture or fix {remaining_pairs} more paired left/right ready view(s) before batch build.")
    next_view = progress.get("next_view_to_fix")
    if next_view:
        actions.extend(next_view_actions(next_view, report))
    actions.extend(unpaired_view_actions(progress))
    actions.extend(blocked_view_actions(report, limit=8))
    if not actions:
        actions.append("Inspect session audit warnings, fix incomplete view folders, and rerun `calibration_cli.py capture audit-session`.")
    return dedupe_strings(actions)[:12]


def next_view_actions(row: dict[str, Any], report: dict[str, Any]) -> list[str]:
    name = str(row.get("name"))
    expected = ", ".join(report.get("expected_files", []))
    actions = []
    left_missing = row.get("left_status") == "missing"
    right_missing = row.get("right_status") == "missing"
    if left_missing and right_missing:
        actions.append(f"Capture both left/{name} and right/{name} with files: {expected}.")
    elif left_missing:
        actions.append(f"Capture left/{name} to pair with the ready/right-side view; expected files: {expected}.")
    elif right_missing:
        actions.append(f"Capture right/{name} to pair with the ready/left-side view; expected files: {expected}.")
    for side in ("left", "right"):
        if row.get(f"{side}_status") == "blocked":
            view = view_by_name(report.get(side, {}), name)
            actions.extend(view_recommended_actions(side, view))
    return actions


def unpaired_view_actions(progress: dict[str, Any]) -> list[str]:
    actions = []
    left_unpaired = progress.get("left_ready_unpaired_views", [])
    right_unpaired = progress.get("right_ready_unpaired_views", [])
    if left_unpaired:
        actions.append("Capture or fix matching right-side views for: " + ", ".join(left_unpaired) + ".")
    if right_unpaired:
        actions.append("Capture or fix matching left-side views for: " + ", ".join(right_unpaired) + ".")
    return actions


def blocked_view_actions(report: dict[str, Any], limit: int) -> list[str]:
    actions = []
    for side in ("left", "right"):
        for view in report.get(side, {}).get("views", []):
            if view.get("status") != "blocked":
                continue
            actions.extend(view_recommended_actions(side, view))
            if len(actions) >= limit:
                return actions
    return actions


def view_recommended_actions(side: str, view: dict[str, Any] | None) -> list[str]:
    if not view:
        return []
    prefix = f"{side}/{view.get('name')}"
    actions = []
    if not view.get("exists"):
        actions.append(f"Create and capture {prefix}; the view directory is missing.")
        return actions
    missing = view.get("missing_files", [])
    if missing:
        actions.append(f"Add missing manifest frames to {prefix}: {', '.join(missing[:6])}.")
    extra_images = view.get("extra_image_files", [])
    if extra_images:
        actions.append(f"Remove extra image files from {prefix}: {', '.join(extra_images[:6])}.")
    quality_failures = view.get("image_quality", {}).get("failures", [])
    if any("low_dynamic_range" in failure for failure in quality_failures):
        actions.append(f"Increase target contrast/exposure or refocus, then recapture {prefix}.")
    if any("inconsistent_frame_dimensions" in failure for failure in quality_failures):
        actions.append(f"Recapture {prefix} with a fixed camera resolution for every phase frame.")
    if any("unreadable" in failure for failure in quality_failures):
        actions.append(f"Replace unreadable image files in {prefix}.")
    sequence_failures = view.get("sequence_signature", {}).get("failures", [])
    if sequence_failures and not missing and not quality_failures:
        actions.append(f"Check display frame order and capture ordering for {prefix}, then recapture the phase sequence.")
    if not actions and view.get("match_mode") == "incomplete":
        actions.append(f"Complete {prefix} so its phase frame count matches the manifest.")
    return actions


def view_by_name(camera_report: dict[str, Any], name: str) -> dict[str, Any] | None:
    for view in camera_report.get("views", []):
        if view.get("name") == name:
            return view
    return None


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


def expected_frame_signature(manifest_path: Path) -> tuple[list[str], list[float]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_files = []
    expected_means = []
    for frame in manifest.get("frames", []):
        relative_path = Path(str(frame.get("path", "")))
        expected_files.append(relative_path.name)
        expected_means.append(expected_frame_mean(manifest_path, frame, relative_path))
    return expected_files, expected_means


def expected_frame_mean(manifest_path: Path, frame: dict[str, Any], relative_path: Path) -> float:
    value = frame.get("mean_intensity")
    try:
        mean = float(value)
    except (TypeError, ValueError):
        mean = float("nan")
    if np.isfinite(mean):
        return mean
    image = cv2.imread(str(manifest_path.parent / relative_path), cv2.IMREAD_GRAYSCALE)
    if image is None:
        return float("nan")
    return float(np.mean(image))


def planned_view_names(session_dir: Path) -> list[str]:
    plan_path = session_dir / "capture_plan.json"
    if not plan_path.exists():
        return []
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return [str(view.get("name")) for view in plan.get("views", []) if view.get("name")]


def inspect_camera(
    camera: str,
    root: Path,
    expected_files: list[str],
    expected_means: list[float],
    planned_names: list[str],
    view_glob: str,
    min_frame_dynamic_range: float,
    max_sequence_mean_residual: float,
    min_sequence_mean_correlation: float,
) -> dict[str, Any]:
    discovered = {path.name for path in root.glob(view_glob) if path.is_dir()} if root.exists() else set()
    names = sorted(set(planned_names) | discovered)
    views = [
        inspect_view(
            root=root,
            name=name,
            expected_files=expected_files,
            expected_means=expected_means,
            min_frame_dynamic_range=min_frame_dynamic_range,
            max_sequence_mean_residual=max_sequence_mean_residual,
            min_sequence_mean_correlation=min_sequence_mean_correlation,
        )
        for name in names
    ]
    ready = [view for view in views if view["status"] == "ready"]
    warnings = []
    if not root.exists():
        warnings.append(f"{camera} root does not exist: {root}")
    for view in views:
        if view["status"] != "ready":
            warnings.append(
                f"{camera}/{view['name']} incomplete: missing={len(view['missing_files'])} "
                f"image_count={view['image_count']} image_failures={len(view['image_quality']['failures'])} "
                f"sequence_failures={len(view['sequence_signature']['failures'])} extra_images={len(view['extra_image_files'])}"
            )
        elif view["match_mode"] == "ordered_fallback":
            warnings.append(
                f"{camera}/{view['name']} frame names differ from manifest; accepting lexicographic order"
            )
        elif view["sequence_signature"]["failures"]:
            warnings.append(
                f"{camera}/{view['name']} manifest frame signature warning: "
                + ", ".join(view["sequence_signature"]["failures"])
            )
        if view["extra_image_files"]:
            warnings.append(f"{camera}/{view['name']} has extra image files: {', '.join(view['extra_image_files'])}")
        if view["extra_non_image_files"]:
            warnings.append(
                f"{camera}/{view['name']} has extra non-image files: {', '.join(view['extra_non_image_files'])}"
            )
    return {
        "camera": camera,
        "root": str(root),
        "views": views,
        "view_count": len(views),
        "ready_views": len(ready),
        "ready_view_names": [view["name"] for view in ready],
        "warnings": warnings,
    }


def inspect_view(
    root: Path,
    name: str,
    expected_files: list[str],
    expected_means: list[float],
    min_frame_dynamic_range: float,
    max_sequence_mean_residual: float,
    min_sequence_mean_correlation: float,
) -> dict[str, Any]:
    view_dir = root / name
    existing_files = sorted(path.name for path in view_dir.iterdir() if path.is_file()) if view_dir.exists() else []
    image_files = sorted(file_name for file_name in existing_files if Path(file_name).suffix.lower() in IMAGE_EXTENSIONS)
    expected_set = set(expected_files)
    image_set = set(image_files)
    exact_match = all(file_name in image_set for file_name in expected_files)
    ordered_fallback = not exact_match and len(image_files) == len(expected_files)
    missing = missing_files(expected_files, image_files, exact_match, ordered_fallback)
    extra_image_files = extra_image_files_for(expected_files, image_files, exact_match, ordered_fallback)
    extra_non_image_files = sorted(
        file_name
        for file_name in existing_files
        if file_name not in expected_set and not file_name.startswith("README") and file_name not in image_set
    )
    sequence_files = frame_sequence_files(expected_files, image_files, exact_match)
    image_quality = (
        inspect_image_quality(view_dir, sequence_files, min_frame_dynamic_range) if view_dir.exists() else empty_image_quality()
    )
    sequence_signature = frame_sequence_signature(
        expected_means=expected_means,
        image_quality=image_quality,
        max_sequence_mean_residual=max_sequence_mean_residual,
        min_sequence_mean_correlation=min_sequence_mean_correlation,
    )
    blocking_sequence_failures = sequence_signature["failures"]
    status = (
        "ready"
        if view_dir.exists()
        and (exact_match or ordered_fallback)
        and not extra_image_files
        and not image_quality["failures"]
        and not blocking_sequence_failures
        else "blocked"
    )
    match_mode = "exact_names" if exact_match else "ordered_fallback" if ordered_fallback else "incomplete"
    return {
        "name": name,
        "path": str(view_dir),
        "exists": view_dir.exists(),
        "status": status,
        "match_mode": match_mode,
        "expected_count": len(expected_files),
        "existing_count": len(existing_files),
        "image_count": len(image_files),
        "image_files": image_files,
        "missing_files": missing,
        "extra_image_files": extra_image_files,
        "extra_non_image_files": extra_non_image_files,
        "extra_files": sorted(extra_image_files + extra_non_image_files),
        "image_quality": image_quality,
        "sequence_signature": sequence_signature,
    }


def frame_sequence_files(expected_files: list[str], image_files: list[str], exact_match: bool) -> list[str]:
    if exact_match:
        return expected_files
    return image_files


def extra_image_files_for(
    expected_files: list[str],
    image_files: list[str],
    exact_match: bool,
    ordered_fallback: bool,
) -> list[str]:
    if ordered_fallback:
        return []
    expected_set = set(expected_files)
    if exact_match or len(image_files) > len(expected_files):
        return sorted(file_name for file_name in image_files if file_name not in expected_set)
    return []


def empty_image_quality() -> dict[str, Any]:
    return {
        "readable_count": 0,
        "unique_shapes_px": [],
        "min_dynamic_range": None,
        "max_dynamic_range": None,
        "frames": [],
        "failures": [],
    }


def frame_sequence_signature(
    expected_means: list[float],
    image_quality: dict[str, Any],
    max_sequence_mean_residual: float,
    min_sequence_mean_correlation: float,
) -> dict[str, Any]:
    observed_means = [frame.get("mean_gray") for frame in image_quality.get("frames", [])]
    if len(expected_means) != len(observed_means):
        return {
            "valid": False,
            "expected_means": expected_means,
            "observed_means": observed_means,
            "affine_alpha": None,
            "affine_beta": None,
            "mean_residual_rms_gray": None,
            "mean_residual_max_abs_gray": None,
            "correlation": None,
            "failures": [f"sequence length {len(observed_means)} != expected {len(expected_means)}"],
        }
    expected = np.asarray(expected_means, dtype=np.float64)
    observed = np.asarray(observed_means, dtype=np.float64)
    finite = np.isfinite(expected) & np.isfinite(observed)
    if np.count_nonzero(finite) < 3:
        return {
            "valid": False,
            "expected_means": expected_means,
            "observed_means": observed_means,
            "affine_alpha": None,
            "affine_beta": None,
            "mean_residual_rms_gray": None,
            "mean_residual_max_abs_gray": None,
            "correlation": None,
            "failures": ["fewer than three finite frame means for sequence signature"],
        }
    x = expected[finite]
    y = observed[finite]
    if float(np.ptp(x)) <= 1e-9:
        return {
            "valid": True,
            "expected_means": expected_means,
            "observed_means": observed_means,
            "affine_alpha": None,
            "affine_beta": None,
            "mean_residual_rms_gray": None,
            "mean_residual_max_abs_gray": None,
            "correlation": None,
            "failures": [],
        }
    design = np.column_stack([x, np.ones_like(x)])
    alpha, beta = np.linalg.lstsq(design, y, rcond=None)[0]
    residual = y - (alpha * x + beta)
    residual_rms = float(np.sqrt(np.mean(residual * residual)))
    residual_max = float(np.max(np.abs(residual)))
    correlation = mean_correlation(x, y)
    failures = []
    if residual_rms > max_sequence_mean_residual:
        failures.append(
            f"mean residual RMS {residual_rms:.3f} > {max_sequence_mean_residual:.3f}"
        )
    if correlation is None or correlation < min_sequence_mean_correlation:
        correlation_text = "nan" if correlation is None else f"{correlation:.3f}"
        failures.append(
            f"mean sequence correlation {correlation_text} < {min_sequence_mean_correlation:.3f}"
        )
    return {
        "valid": not failures,
        "expected_means": expected.tolist(),
        "observed_means": observed.tolist(),
        "affine_alpha": float(alpha),
        "affine_beta": float(beta),
        "mean_residual_rms_gray": residual_rms,
        "mean_residual_max_abs_gray": residual_max,
        "correlation": correlation,
        "failures": failures,
    }


def mean_correlation(expected: np.ndarray, observed: np.ndarray) -> float | None:
    if float(np.ptp(observed)) <= 1e-9:
        return None
    matrix = np.corrcoef(expected, observed)
    value = float(matrix[0, 1])
    return value if np.isfinite(value) else None


def inspect_image_quality(view_dir: Path, image_files: list[str], min_frame_dynamic_range: float) -> dict[str, Any]:
    rows = []
    shapes: list[tuple[int, int]] = []
    dynamic_ranges = []
    failures = []
    for file_name in image_files:
        path = view_dir / file_name
        frame = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        row: dict[str, Any] = {"file": file_name, "readable": frame is not None}
        if frame is None:
            failures.append(f"unreadable:{file_name}")
            rows.append(row)
            continue
        height, width = frame.shape[:2]
        shape = (int(width), int(height))
        shapes.append(shape)
        p01, p99 = np.percentile(frame, [1, 99])
        dynamic_range = float(p99 - p01)
        dynamic_ranges.append(dynamic_range)
        row.update(
            {
                "width_px": shape[0],
                "height_px": shape[1],
                "mean_gray": float(np.mean(frame)),
                "std_gray": float(np.std(frame)),
                "p01_gray": float(p01),
                "p99_gray": float(p99),
                "dynamic_range_gray": dynamic_range,
            }
        )
        if dynamic_range < min_frame_dynamic_range:
            failures.append(
                f"low_dynamic_range:{file_name}={dynamic_range:.3f}<min_frame_dynamic_range={min_frame_dynamic_range:.3f}"
            )
        rows.append(row)
    unique_shapes = sorted(set(shapes))
    if len(unique_shapes) > 1:
        failures.append("inconsistent_frame_dimensions")
    return {
        "readable_count": len(shapes),
        "unique_shapes_px": [list(shape) for shape in unique_shapes],
        "min_dynamic_range": float(min(dynamic_ranges)) if dynamic_ranges else None,
        "max_dynamic_range": float(max(dynamic_ranges)) if dynamic_ranges else None,
        "frames": rows,
        "failures": failures,
    }


def missing_files(
    expected_files: list[str],
    image_files: list[str],
    exact_match: bool,
    ordered_fallback: bool,
) -> list[str]:
    if ordered_fallback:
        return []
    expected_set = set(expected_files)
    image_set = set(image_files)
    if exact_match:
        return [file_name for file_name in expected_files if file_name not in image_set]
    if len(image_files) < len(expected_files):
        if expected_set & image_set:
            return [file_name for file_name in expected_files if file_name not in image_set]
        return expected_files[len(image_files) :]
    return [file_name for file_name in expected_files if file_name not in image_set]


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Phase Capture Session Audit",
        "",
        f"- status: {report['status']}",
        f"- accepted: {report['accepted']}",
        f"- paired ready views: {report['paired_ready_count']}",
        f"- remaining pairs needed: {report['capture_progress']['remaining_pairs_needed']}",
        f"- next view to fix: {next_view_name(report['capture_progress'].get('next_view_to_fix'))}",
        f"- expected files: {', '.join(report['expected_files'])}",
        "",
        "| camera | views | ready views | root |",
        "|---|---:|---:|---|",
    ]
    for side in ("left", "right"):
        item = report[side]
        lines.append(f"| {side} | {item['view_count']} | {item['ready_views']} | {item['root']} |")
    lines.extend(
        [
            "",
            "## Capture Progress",
            "",
            "| view | pair status | left | right | reasons |",
            "|---|---|---|---|---|",
        ]
    )
    for row in report["capture_progress"]["pairs"]:
        lines.append(
            "| "
            + " | ".join(
                [
                    row["name"],
                    row["pair_status"],
                    row["left_status"],
                    row["right_status"],
                    "; ".join(row["reasons"]),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Views",
            "",
            "| camera | view | status | mode | images | missing | extra images | shape | min dynamic range | mean corr | mean residual | image failures | sequence failures |",
            "|---|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|",
        ]
    )
    for side in ("left", "right"):
        for view in report[side]["views"]:
            quality = view["image_quality"]
            signature = view["sequence_signature"]
            shapes = ",".join(f"{shape[0]}x{shape[1]}" for shape in quality["unique_shapes_px"]) or "none"
            min_dynamic_range = quality["min_dynamic_range"]
            min_dynamic_text = "nan" if min_dynamic_range is None else f"{float(min_dynamic_range):.3f}"
            lines.append(
                f"| {side} | {view['name']} | {view['status']} | {view['match_mode']} | {view['image_count']} | "
                f"{len(view['missing_files'])} | {len(view['extra_image_files'])} | {shapes} | {min_dynamic_text} | "
                f"{format_optional(signature.get('correlation'))} | {format_optional(signature.get('mean_residual_rms_gray'))} | "
                f"{len(quality['failures'])} | {len(signature['failures'])} |"
            )
    if report["failures"]:
        lines.extend(["", "## Failures", ""])
        lines.extend(f"- {item}" for item in report["failures"])
    if report["warnings"]:
        lines.extend(["", "## Warnings", ""])
        lines.extend(f"- {item}" for item in report["warnings"])
    if report.get("recommended_actions"):
        lines.extend(["", "## Recommended Actions", ""])
        lines.extend(f"- {item}" for item in report["recommended_actions"])
    lines.append("")
    lines.append(
        "Interpretation: this audit checks session frame presence and basic image health. Later gates still validate corners, exposure consistency, phase contrast, and decode quality."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: Any) -> str:
    if value is None:
        return "nan"
    return f"{float(value):.3f}"


def next_view_name(row: dict[str, Any] | None) -> str:
    if not row:
        return "none"
    return str(row.get("name", "unknown"))
