from __future__ import annotations

from dataclasses import dataclass
import glob
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.models import ArtifactStatus, json_ready, utc_now_iso
from tennisbotcv.calibration.targets.phase_assets import expected_frames, load_manifest
from tennisbotcv.calibration.workflows.phase_capture_batch import resolve_path, sanitize_view_name
from tennisbotcv.calibration.workflows.phase_capture_sequence import IMAGE_EXTENSIONS


@dataclass(frozen=True)
class PhaseRoutePreflightLimits:
    min_views: int
    min_pairs: int
    min_corner_area_px: float
    min_center_span_x: float
    min_center_span_y: float
    min_area_range_ratio: float
    allow_weak_coverage: bool

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseRoutePreflightReport:
    created_at: str
    status: ArtifactStatus
    accepted: bool
    manifest_path: str
    expected_frame_count: int | None
    limits: PhaseRoutePreflightLimits
    left: dict[str, Any]
    right: dict[str, Any]
    pairs: dict[str, Any]
    image_size: dict[str, Any]
    coverage: dict[str, Any]
    failures: list[dict[str, Any]]
    warnings: list[dict[str, Any]]
    recommended_actions: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def build_preflight_report(
    manifest_path: Path,
    left_batch_path: Path,
    right_batch_path: Path,
    min_views: int,
    min_pairs: int,
    min_corner_area_px: float,
    min_center_span_x: float,
    min_center_span_y: float,
    min_area_range_ratio: float,
    allow_weak_coverage: bool,
) -> dict[str, Any]:
    manifest_path = manifest_path.resolve()
    failures: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    manifest = load_route_manifest(manifest_path, failures)
    expected_frame_count = expected_frames(manifest.get("target", {})) if manifest else None
    left = inspect_batch(
        camera="left",
        batch_path=left_batch_path,
        route_manifest_path=manifest_path,
        expected_frame_count=expected_frame_count,
        min_corner_area_px=min_corner_area_px,
    )
    right = inspect_batch(
        camera="right",
        batch_path=right_batch_path,
        route_manifest_path=manifest_path,
        expected_frame_count=expected_frame_count,
        min_corner_area_px=min_corner_area_px,
    )
    failures.extend(left["failures"])
    failures.extend(right["failures"])
    warnings.extend(left["warnings"])
    warnings.extend(right["warnings"])
    pair_report = paired_view_report(left, right, min_pairs)
    failures.extend(pair_report["failures"])
    warnings.extend(pair_report["warnings"])
    add_count_failure(failures, "left", "min_views", len(left["views"]), min_views)
    add_count_failure(failures, "right", "min_views", len(right["views"]), min_views)
    image_size_report = common_image_size_report(left, right)
    failures.extend(image_size_report["failures"])
    coverage_report = route_coverage_report(
        left=left,
        right=right,
        paired_view_names=pair_report["paired_ready_views"],
        min_center_span_x=min_center_span_x,
        min_center_span_y=min_center_span_y,
        min_area_range_ratio=min_area_range_ratio,
        allow_weak_coverage=allow_weak_coverage,
    )
    failures.extend(coverage_report["failures"])
    warnings.extend(coverage_report["warnings"])
    accepted = not failures
    draft = PhaseRoutePreflightReport(
        created_at=utc_now_iso(),
        status=ArtifactStatus.READY if accepted else ArtifactStatus.BLOCKED,
        accepted=accepted,
        manifest_path=str(manifest_path),
        expected_frame_count=expected_frame_count,
        limits=PhaseRoutePreflightLimits(
            min_views=int(min_views),
            min_pairs=int(min_pairs),
            min_corner_area_px=float(min_corner_area_px),
            min_center_span_x=float(min_center_span_x),
            min_center_span_y=float(min_center_span_y),
            min_area_range_ratio=float(min_area_range_ratio),
            allow_weak_coverage=bool(allow_weak_coverage),
        ),
        left=left,
        right=right,
        pairs=pair_report,
        image_size=image_size_report,
        coverage=coverage_report,
        failures=failures,
        warnings=warnings,
        recommended_actions=[],
    )
    return PhaseRoutePreflightReport(
        created_at=draft.created_at,
        status=draft.status,
        accepted=draft.accepted,
        manifest_path=draft.manifest_path,
        expected_frame_count=draft.expected_frame_count,
        limits=draft.limits,
        left=draft.left,
        right=draft.right,
        pairs=draft.pairs,
        image_size=draft.image_size,
        coverage=draft.coverage,
        failures=draft.failures,
        warnings=draft.warnings,
        recommended_actions=preflight_recommended_actions(draft.to_json_dict()),
    ).to_json_dict()


def load_route_manifest(path: Path, failures: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not path.exists():
        failures.append(failure("manifest", "missing_route_manifest", str(path)))
        return None
    try:
        return load_manifest(path)
    except Exception as error:  # pragma: no cover - defensive CLI diagnostics
        failures.append(failure("manifest", "invalid_route_manifest", str(error)))
        return None


def inspect_batch(
    camera: str,
    batch_path: Path,
    route_manifest_path: Path,
    expected_frame_count: int | None,
    min_corner_area_px: float,
) -> dict[str, Any]:
    failures: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    batch_path = batch_path.resolve()
    batch = load_batch(batch_path, camera, failures)
    if batch is None:
        return empty_batch_report(camera, batch_path, failures, warnings)
    base_dir = batch_path.parent
    batch_manifest_path = resolve_path(str(batch.get("target_manifest", "")), base_dir).resolve()
    if batch_manifest_path != route_manifest_path:
        failures.append(
            failure(
                camera,
                "target_manifest_mismatch",
                f"batch uses {batch_manifest_path}, route uses {route_manifest_path}",
            )
        )
    views = []
    names_seen: set[str] = set()
    for index, raw_view in enumerate(batch.get("views", [])):
        view = inspect_view(
            camera=camera,
            index=index,
            raw_view=raw_view,
            base_dir=base_dir,
            expected_frame_count=expected_frame_count,
            min_corner_area_px=min_corner_area_px,
        )
        if view["name"] in names_seen:
            failures.append(failure(camera, "duplicate_view_name", view["name"]))
            view["status"] = "blocked"
        names_seen.add(view["name"])
        failures.extend(view.pop("failures"))
        warnings.extend(view.pop("warnings"))
        views.append(view)
    if not views:
        failures.append(failure(camera, "no_views", str(batch_path)))
    return {
        "camera": camera,
        "batch_manifest": str(batch_path),
        "target_manifest": str(batch_manifest_path),
        "views": views,
        "failures": failures,
        "warnings": warnings,
    }


def load_batch(path: Path, camera: str, failures: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not path.exists():
        failures.append(failure(camera, "missing_batch_manifest", str(path)))
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        failures.append(failure(camera, "invalid_batch_json", str(error)))
        return None


def empty_batch_report(
    camera: str,
    batch_path: Path,
    failures: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "camera": camera,
        "batch_manifest": str(batch_path),
        "target_manifest": None,
        "views": [],
        "failures": failures,
        "warnings": warnings,
    }


def inspect_view(
    camera: str,
    index: int,
    raw_view: Any,
    base_dir: Path,
    expected_frame_count: int | None,
    min_corner_area_px: float,
) -> dict[str, Any]:
    failures: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    if not isinstance(raw_view, dict):
        view_name = f"view{index + 1:03d}"
        failures.append(failure(camera, "invalid_view_record", f"{view_name} is not an object"))
        return blocked_view(view_name, failures, warnings)
    view_name = sanitize_view_name(str(raw_view.get("name") or f"view{index + 1:03d}"))
    frame_paths, path_source, frame_failures = resolve_frame_paths(raw_view, base_dir)
    failures.extend(failure(camera, "frame_input", item, view_name) for item in frame_failures)
    frame_report = inspect_frames(frame_paths, expected_frame_count)
    failures.extend(failure(camera, "frame_check", item, view_name) for item in frame_report["failures"])
    corner_report = inspect_corners(raw_view.get("image_corners"), frame_report, min_corner_area_px)
    failures.extend(failure(camera, "corner_check", item, view_name) for item in corner_report["failures"])
    warnings.extend(warning(camera, "corner_check", item, view_name) for item in corner_report["warnings"])
    planned_target = inspect_planned_target(raw_view, corner_report)
    warnings.extend(warning(camera, "planned_target", item, view_name) for item in planned_target["warnings"])
    status = "ready" if not failures else "blocked"
    return {
        "name": view_name,
        "status": status,
        "path_source": path_source,
        "frames": frame_report,
        "corners": corner_report,
        "planned_target": planned_target,
        "failures": failures,
        "warnings": warnings,
    }


def blocked_view(
    view_name: str,
    failures: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "name": view_name,
        "status": "blocked",
        "path_source": None,
        "frames": {"paths": [], "count": 0, "unique_shapes_px": [], "failures": []},
        "corners": {"valid": False, "failures": []},
        "failures": failures,
        "warnings": warnings,
    }


def resolve_frame_paths(raw_view: dict[str, Any], base_dir: Path) -> tuple[list[Path], str, list[str]]:
    capture_glob = str(raw_view.get("capture_glob", "")).strip()
    frames_dir_value = str(raw_view.get("frames_dir", "")).strip()
    failures = []
    if capture_glob and frames_dir_value:
        return [], "invalid", ["view cannot use both capture_glob and frames_dir"]
    if capture_glob:
        glob_pattern = capture_glob if Path(capture_glob).is_absolute() else str(base_dir / capture_glob)
        return [Path(item) for item in sorted(glob.glob(glob_pattern))], f"glob:{glob_pattern}", failures
    if frames_dir_value:
        frames_dir = resolve_path(frames_dir_value, base_dir)
        paths: list[Path] = []
        for extension in IMAGE_EXTENSIONS:
            paths.extend(sorted(frames_dir.glob(extension)))
        return sorted(set(paths)), f"dir:{frames_dir}", failures
    return [], "missing", ["view must provide capture_glob or frames_dir"]


def inspect_frames(paths: list[Path], expected_frame_count: int | None) -> dict[str, Any]:
    failures = []
    rows = []
    shapes = []
    if expected_frame_count is not None and len(paths) != expected_frame_count:
        failures.append(f"frame_count={len(paths)} expected={expected_frame_count}")
    if not paths:
        failures.append("no frame paths matched")
    for index, path in enumerate(paths):
        row: dict[str, Any] = {"index": index, "path": str(path), "exists": path.exists()}
        if not path.exists():
            failures.append(f"missing frame: {path}")
            rows.append(row)
            continue
        frame = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if frame is None:
            failures.append(f"unreadable frame: {path}")
            row["exists"] = False
            rows.append(row)
            continue
        height, width = frame.shape[:2]
        shape = (int(width), int(height))
        shapes.append(shape)
        row.update({"width_px": shape[0], "height_px": shape[1]})
        rows.append(row)
    unique_shapes = sorted(set(shapes))
    if len(unique_shapes) > 1:
        failures.append("frame dimensions are not consistent within view")
    return {
        "count": len(paths),
        "readable_count": len(shapes),
        "unique_shapes_px": [list(shape) for shape in unique_shapes],
        "first_shape_px": list(unique_shapes[0]) if len(unique_shapes) == 1 else None,
        "paths": rows,
        "failures": failures,
    }


def inspect_corners(value: Any, frame_report: dict[str, Any], min_corner_area_px: float) -> dict[str, Any]:
    failures = []
    warnings = []
    corners = parse_corners(value)
    if corners is None:
        failures.append("image_corners must contain four [x, y] pairs")
        return {"valid": False, "corners_px": None, "area_px2": None, "failures": failures, "warnings": warnings}
    if not np.all(np.isfinite(corners)):
        failures.append("image_corners contain non-finite values")
    signed_area = polygon_signed_area(corners)
    area = abs(signed_area)
    if area < min_corner_area_px:
        failures.append(f"corner quadrilateral area {area:.3f}px^2 is below {min_corner_area_px:.3f}px^2")
    if signed_area <= 0:
        failures.append("corner order is not top-left, top-right, bottom-right, bottom-left")
    shape = frame_report.get("first_shape_px")
    if shape:
        width, height = float(shape[0]), float(shape[1])
        out_of_bounds = (
            float(np.min(corners[:, 0])) < -0.5
            or float(np.max(corners[:, 0])) > width - 0.5
            or float(np.min(corners[:, 1])) < -0.5
            or float(np.max(corners[:, 1])) > height - 0.5
        )
        if out_of_bounds:
            failures.append("image_corners are outside the captured frame")
    else:
        warnings.append("cannot check image_corners bounds because frame size is unavailable")
    return {
        "valid": not failures,
        "corners_px": corners.tolist(),
        "area_px2": float(area),
        "signed_area_px2": float(signed_area),
        "geometry": corner_geometry(corners, shape),
        "failures": failures,
        "warnings": warnings,
    }


def inspect_planned_target(raw_view: dict[str, Any], corner_report: dict[str, Any]) -> dict[str, Any]:
    target_center = parse_float_pair(raw_view.get("target_center_norm"))
    target_area = parse_optional_float(raw_view.get("target_area_fraction"))
    tolerance = raw_view.get("target_tolerance") if isinstance(raw_view.get("target_tolerance"), dict) else {}
    center_tolerance = parse_optional_float(tolerance.get("center_norm")) or 0.08
    area_tolerance = parse_optional_float(tolerance.get("area_fraction")) or 0.05
    available = target_center is not None or target_area is not None
    report = {
        "available": available,
        "target_center_norm": target_center,
        "target_area_fraction": target_area,
        "tolerance": {
            "center_norm": center_tolerance,
            "area_fraction": area_tolerance,
        },
        "center_error_norm": None,
        "area_error_fraction": None,
        "warnings": [],
    }
    if not available:
        return report
    geometry = corner_report.get("geometry", {})
    actual_center = geometry.get("center_norm")
    actual_area = geometry.get("area_fraction")
    if target_center is not None:
        if actual_center is None:
            report["warnings"].append("cannot compare planned center because corner geometry is unavailable")
        else:
            center_error = max(
                abs(float(actual_center[0]) - float(target_center[0])),
                abs(float(actual_center[1]) - float(target_center[1])),
            )
            report["center_error_norm"] = float(center_error)
            if center_error > center_tolerance:
                report["warnings"].append(
                    f"center target error {center_error:.3f} > tolerance {center_tolerance:.3f}"
                )
    if target_area is not None:
        if actual_area is None:
            report["warnings"].append("cannot compare planned area because corner geometry is unavailable")
        else:
            area_error = abs(float(actual_area) - float(target_area))
            report["area_error_fraction"] = float(area_error)
            if area_error > area_tolerance:
                report["warnings"].append(
                    f"area target error {area_error:.3f} > tolerance {area_tolerance:.3f}"
                )
    return report


def parse_float_pair(value: Any) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    try:
        pair = [float(value[0]), float(value[1])]
    except (TypeError, ValueError):
        return None
    if not np.all(np.isfinite(pair)):
        return None
    return pair


def parse_optional_float(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(result):
        return None
    return result


def parse_corners(value: Any) -> np.ndarray | None:
    if isinstance(value, str):
        parts = [item.strip() for item in value.split(";") if item.strip()]
        if len(parts) != 4:
            return None
        pairs = []
        for part in parts:
            try:
                numbers = [float(item.strip()) for item in part.split(",")]
            except ValueError:
                return None
            if len(numbers) != 2:
                return None
            pairs.append(numbers)
        return np.asarray(pairs, dtype=np.float64)
    if not isinstance(value, list) or len(value) != 4:
        return None
    pairs = []
    for pair in value:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            return None
        try:
            pairs.append([float(pair[0]), float(pair[1])])
        except (TypeError, ValueError):
            return None
    return np.asarray(pairs, dtype=np.float64)


def polygon_signed_area(corners: np.ndarray) -> float:
    x = corners[:, 0]
    y = corners[:, 1]
    return float(0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def corner_geometry(corners: np.ndarray, shape: list[int] | None) -> dict[str, Any]:
    center = np.mean(corners, axis=0)
    edge_lengths = np.linalg.norm(np.roll(corners, -1, axis=0) - corners, axis=1)
    top, right, bottom, left = [float(value) for value in edge_lengths]
    top_bottom_ratio = safe_min_max_ratio(top, bottom)
    left_right_ratio = safe_min_max_ratio(left, right)
    perspective_skew = max(abs(1.0 - top_bottom_ratio), abs(1.0 - left_right_ratio))
    geometry = {
        "center_px": center.tolist(),
        "edge_lengths_px": {
            "top": top,
            "right": right,
            "bottom": bottom,
            "left": left,
        },
        "top_bottom_minmax_ratio": top_bottom_ratio,
        "left_right_minmax_ratio": left_right_ratio,
        "perspective_skew": float(perspective_skew),
    }
    if shape:
        width, height = float(shape[0]), float(shape[1])
        geometry["center_norm"] = [float(center[0] / max(width, 1.0)), float(center[1] / max(height, 1.0))]
        geometry["bbox_norm"] = [
            float(np.min(corners[:, 0]) / max(width, 1.0)),
            float(np.min(corners[:, 1]) / max(height, 1.0)),
            float(np.max(corners[:, 0]) / max(width, 1.0)),
            float(np.max(corners[:, 1]) / max(height, 1.0)),
        ]
        geometry["area_fraction"] = float(abs(polygon_signed_area(corners)) / max(width * height, 1.0))
    else:
        geometry["center_norm"] = None
        geometry["bbox_norm"] = None
        geometry["area_fraction"] = None
    return geometry


def safe_min_max_ratio(a: float, b: float) -> float:
    values = [abs(float(a)), abs(float(b))]
    maximum = max(values)
    if maximum <= 1e-9:
        return 1.0
    return min(values) / maximum


def paired_view_report(left: dict[str, Any], right: dict[str, Any], min_pairs: int) -> dict[str, Any]:
    failures = []
    warnings = []
    left_names = {view["name"] for view in left.get("views", []) if view.get("status") == "ready"}
    right_names = {view["name"] for view in right.get("views", []) if view.get("status") == "ready"}
    paired = sorted(left_names & right_names)
    unmatched_left = sorted(left_names - right_names)
    unmatched_right = sorted(right_names - left_names)
    if len(paired) < min_pairs:
        failures.append(f"paired_views={len(paired)} expected>={min_pairs}")
    if unmatched_left:
        warnings.append(f"left-only ready views: {', '.join(unmatched_left)}")
    if unmatched_right:
        warnings.append(f"right-only ready views: {', '.join(unmatched_right)}")
    return {
        "paired_ready_views": paired,
        "paired_ready_count": len(paired),
        "unmatched_left_ready_views": unmatched_left,
        "unmatched_right_ready_views": unmatched_right,
        "failures": [failure("stereo", "paired_views", item) for item in failures],
        "warnings": [warning("stereo", "paired_views", item) for item in warnings],
    }


def common_image_size_report(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    failures = []
    shapes = []
    for side in (left, right):
        for view in side.get("views", []):
            shape = view.get("frames", {}).get("first_shape_px")
            if shape and view.get("status") == "ready":
                shapes.append(tuple(shape))
    unique_shapes = sorted(set(shapes))
    if len(unique_shapes) > 1:
        failures.append(f"ready views have multiple image sizes: {unique_shapes}")
    return {
        "common_shape_px": list(unique_shapes[0]) if len(unique_shapes) == 1 else None,
        "unique_shapes_px": [list(shape) for shape in unique_shapes],
        "failures": [failure("stereo", "image_size", item) for item in failures],
    }


def route_coverage_report(
    left: dict[str, Any],
    right: dict[str, Any],
    paired_view_names: list[str],
    min_center_span_x: float,
    min_center_span_y: float,
    min_area_range_ratio: float,
    allow_weak_coverage: bool,
) -> dict[str, Any]:
    failures = []
    warnings = []
    left_report, left_failures, left_warnings = camera_coverage_report(
        camera="left",
        views=left.get("views", []),
        min_center_span_x=min_center_span_x,
        min_center_span_y=min_center_span_y,
        min_area_range_ratio=min_area_range_ratio,
        allow_weak_coverage=allow_weak_coverage,
    )
    right_report, right_failures, right_warnings = camera_coverage_report(
        camera="right",
        views=right.get("views", []),
        min_center_span_x=min_center_span_x,
        min_center_span_y=min_center_span_y,
        min_area_range_ratio=min_area_range_ratio,
        allow_weak_coverage=allow_weak_coverage,
    )
    paired_left_report, paired_left_failures, paired_left_warnings = camera_coverage_report(
        camera="stereo_left_paired",
        views=filter_views_by_name(left.get("views", []), paired_view_names),
        min_center_span_x=min_center_span_x,
        min_center_span_y=min_center_span_y,
        min_area_range_ratio=min_area_range_ratio,
        allow_weak_coverage=allow_weak_coverage,
    )
    paired_right_report, paired_right_failures, paired_right_warnings = camera_coverage_report(
        camera="stereo_right_paired",
        views=filter_views_by_name(right.get("views", []), paired_view_names),
        min_center_span_x=min_center_span_x,
        min_center_span_y=min_center_span_y,
        min_area_range_ratio=min_area_range_ratio,
        allow_weak_coverage=allow_weak_coverage,
    )
    failures.extend(left_failures)
    failures.extend(right_failures)
    failures.extend(paired_left_failures)
    failures.extend(paired_right_failures)
    warnings.extend(left_warnings)
    warnings.extend(right_warnings)
    warnings.extend(paired_left_warnings)
    warnings.extend(paired_right_warnings)
    return {
        "left": left_report,
        "right": right_report,
        "stereo_left_paired": paired_left_report,
        "stereo_right_paired": paired_right_report,
        "failures": failures,
        "warnings": warnings,
    }


def filter_views_by_name(views: list[dict[str, Any]], names: list[str]) -> list[dict[str, Any]]:
    allowed = set(names)
    return [view for view in views if view.get("name") in allowed]


def camera_coverage_report(
    camera: str,
    views: list[dict[str, Any]],
    min_center_span_x: float,
    min_center_span_y: float,
    min_area_range_ratio: float,
    allow_weak_coverage: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    ready = [view for view in views if view.get("status") == "ready" and view.get("corners", {}).get("geometry")]
    metrics = coverage_metrics(ready)
    issues = coverage_limit_issues(
        camera=camera,
        metrics=metrics,
        min_center_span_x=min_center_span_x,
        min_center_span_y=min_center_span_y,
        min_area_range_ratio=min_area_range_ratio,
        issue_fn=warning if allow_weak_coverage else failure,
    )
    report = {
        "ready_views": len(ready),
        "view_names": [view["name"] for view in ready],
    }
    report.update(metrics)
    if allow_weak_coverage:
        return report, [], issues
    return report, issues, []


def coverage_metrics(views: list[dict[str, Any]]) -> dict[str, Any]:
    centers = []
    areas = []
    skews = []
    for view in views:
        geometry = view.get("corners", {}).get("geometry", {})
        center = geometry.get("center_norm")
        area = geometry.get("area_fraction")
        skew = geometry.get("perspective_skew")
        if center is not None:
            centers.append(center)
        if area is not None:
            areas.append(float(area))
        if skew is not None:
            skews.append(float(skew))
    if centers:
        center_array = np.asarray(centers, dtype=np.float64)
        center_min = np.min(center_array, axis=0).tolist()
        center_max = np.max(center_array, axis=0).tolist()
        center_span = (np.max(center_array, axis=0) - np.min(center_array, axis=0)).tolist()
    else:
        center_min = [None, None]
        center_max = [None, None]
        center_span = [None, None]
    area_min = min(areas) if areas else None
    area_max = max(areas) if areas else None
    area_range_ratio = safe_ratio(area_max, area_min)
    return {
        "center_min_norm": center_min,
        "center_max_norm": center_max,
        "center_span_norm": center_span,
        "area_fraction_min": area_min,
        "area_fraction_max": area_max,
        "area_range_ratio": area_range_ratio,
        "perspective_skew_min": min(skews) if skews else None,
        "perspective_skew_max": max(skews) if skews else None,
        "perspective_skew_range": (max(skews) - min(skews)) if len(skews) >= 2 else None,
    }


def safe_ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator <= 1e-12:
        return None
    return float(numerator / denominator)


def coverage_limit_issues(
    camera: str,
    metrics: dict[str, Any],
    min_center_span_x: float,
    min_center_span_y: float,
    min_area_range_ratio: float,
    issue_fn: Any,
) -> list[dict[str, Any]]:
    issues = []
    center_span = metrics.get("center_span_norm") or [None, None]
    area_range_ratio = metrics.get("area_range_ratio")
    if center_span[0] is not None and center_span[0] < min_center_span_x:
        issues.append(
            issue_fn(camera, "coverage", f"center x span {center_span[0]:.3f} < {min_center_span_x:.3f}")
        )
    if center_span[1] is not None and center_span[1] < min_center_span_y:
        issues.append(
            issue_fn(camera, "coverage", f"center y span {center_span[1]:.3f} < {min_center_span_y:.3f}")
        )
    if area_range_ratio is not None and area_range_ratio < min_area_range_ratio:
        issues.append(
            issue_fn(camera, "coverage", f"target area range ratio {area_range_ratio:.3f} < {min_area_range_ratio:.3f}")
        )
    return issues


def add_count_failure(
    failures: list[dict[str, Any]],
    camera: str,
    check: str,
    observed: int,
    expected_min: int,
) -> None:
    if observed < expected_min:
        failures.append(failure(camera, check, f"views={observed} expected>={expected_min}"))


def preflight_recommended_actions(report: dict[str, Any]) -> list[str]:
    if report.get("accepted"):
        return []
    failures = report.get("failures", [])
    actions: list[str] = []
    if has_issue(failures, "manifest", "missing_route_manifest"):
        actions.append("Generate or pass the phase target manifest before preflight.")
    if has_issue(failures, "manifest", "invalid_route_manifest"):
        actions.append("Fix manifest JSON/target metadata, then rerun paired capture preflight.")
    for side in ("left", "right"):
        if has_issue(failures, side, "missing_batch_manifest") or has_issue(failures, side, "no_views"):
            actions.append(
                f"Generate {side}/phase_capture_batch.json with `calibration_cli.py capture build-batches` or add ready {side} views."
            )
        if has_issue(failures, side, "invalid_batch_json"):
            actions.append(f"Fix invalid JSON in the {side} batch manifest.")
        if has_issue(failures, side, "target_manifest_mismatch"):
            actions.append(f"Use the same target manifest for the route and the {side} batch manifest.")
        if has_issue(failures, side, "duplicate_view_name"):
            actions.append(f"Rename duplicate {side} view records so every view name is unique.")
        if has_issue(failures, side, "min_views"):
            actions.append(f"Add more accepted {side} views or fix blocked {side} view records.")
    if has_issue(failures, "stereo", "paired_views"):
        actions.append("Add/fix same-name left/right views until paired ready views meet the minimum.")
    if has_issue(failures, "stereo", "image_size"):
        actions.append("Recapture or filter views so all ready left/right views share one image resolution.")
    if has_issue(failures, None, "coverage"):
        actions.append("Add more varied capture poses: move target center in x/y, vary distance/scale, and add perspective tilt.")
    actions.extend(unmatched_pair_actions(report.get("pairs", {})))
    actions.extend(view_issue_actions(failures))
    return dedupe_strings(actions)[:14]


def has_issue(issues: list[dict[str, Any]], camera: str | None, check: str) -> bool:
    return any(
        issue.get("check") == check and (camera is None or issue.get("camera") == camera)
        for issue in issues
    )


def unmatched_pair_actions(pair_report: dict[str, Any]) -> list[str]:
    actions = []
    left_only = pair_report.get("unmatched_left_ready_views", [])
    right_only = pair_report.get("unmatched_right_ready_views", [])
    if left_only:
        actions.append("Capture or fix matching right-side views for: " + ", ".join(left_only) + ".")
    if right_only:
        actions.append("Capture or fix matching left-side views for: " + ", ".join(right_only) + ".")
    return actions


def view_issue_actions(failures: list[dict[str, Any]]) -> list[str]:
    actions = []
    for item in failures:
        camera = item.get("camera")
        view = item.get("view")
        if not view:
            continue
        message = str(item.get("message", ""))
        prefix = f"{camera}/{view}"
        check = item.get("check")
        if check == "frame_input":
            actions.append(f"Fix {prefix} frame source: use either capture_glob or frames_dir, and make it resolve to phase frames.")
        elif check == "frame_check":
            actions.append(frame_check_action(prefix, message))
        elif check == "corner_check":
            actions.append(corner_check_action(prefix, message))
    return actions


def frame_check_action(prefix: str, message: str) -> str:
    if message.startswith("frame_count=") or message == "no frame paths matched":
        return f"Recapture or point {prefix} at the full manifest phase-frame sequence."
    if "unreadable frame" in message:
        return f"Replace unreadable phase images in {prefix}."
    if "frame dimensions are not consistent" in message:
        return f"Recapture {prefix} with fixed camera resolution for every phase frame."
    if "missing frame" in message:
        return f"Add the missing phase image file for {prefix}."
    return f"Fix phase frame inputs for {prefix}: {message}."


def corner_check_action(prefix: str, message: str) -> str:
    if "image_corners must contain" in message:
        return f"Generate/review image_corners for {prefix} with `calibration_cli.py capture propose-corners`."
    if "corner order" in message:
        return f"Reorder {prefix} image_corners as top-left, top-right, bottom-right, bottom-left."
    if "outside the captured frame" in message:
        return f"Correct {prefix} image_corners so all four corners lie inside the captured frame."
    if "corner quadrilateral area" in message:
        return f"Use a larger/closer target view or correct bad corners for {prefix}; the quadrilateral is too small."
    return f"Fix image_corners for {prefix}: {message}."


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


def failure(camera: str, check: str, message: str, view: str | None = None) -> dict[str, Any]:
    return issue("failure", camera, check, message, view)


def warning(camera: str, check: str, message: str, view: str | None = None) -> dict[str, Any]:
    return issue("warning", camera, check, message, view)


def issue(kind: str, camera: str, check: str, message: str, view: str | None) -> dict[str, Any]:
    item = {"kind": kind, "camera": camera, "check": check, "message": message}
    if view is not None:
        item["view"] = view
    return item


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Phase Capture Route Preflight",
        "",
        f"- status: {report['status']}",
        f"- accepted: {report['accepted']}",
        f"- failures: {len(report['failures'])}",
        f"- warnings: {len(report['warnings'])}",
        f"- paired ready views: {report['pairs']['paired_ready_count']}",
        f"- common image size: {report['image_size'].get('common_shape_px')}",
        "",
        "## Cameras",
        "",
        "| camera | views | ready views | batch manifest |",
        "|---|---:|---:|---|",
    ]
    for side in ("left", "right"):
        camera = report[side]
        views = camera.get("views", [])
        ready = [view for view in views if view.get("status") == "ready"]
        lines.append(f"| {side} | {len(views)} | {len(ready)} | {camera.get('batch_manifest')} |")
    lines.extend(
        [
            "",
            "## Coverage Diagnostics",
            "",
            "| set | views | center span x | center span y | area min | area max | area ratio | skew max |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, item in report.get("coverage", {}).items():
        if name in {"failures", "warnings"}:
            continue
        span = item.get("center_span_norm") or [None, None]
        lines.append(
            "| "
            + " | ".join(
                [
                    name,
                    str(item.get("ready_views")),
                    format_optional(span[0]),
                    format_optional(span[1]),
                    format_optional(item.get("area_fraction_min")),
                    format_optional(item.get("area_fraction_max")),
                    format_optional(item.get("area_range_ratio")),
                    format_optional(item.get("perspective_skew_max")),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## View Checks",
            "",
            "| camera | view | status | frames | shape | corner area | center err | area err |",
            "|---|---|---|---:|---|---:|---:|---:|",
        ]
    )
    for side in ("left", "right"):
        for view in report[side].get("views", []):
            planned_target = view.get("planned_target", {})
            lines.append(
                "| "
                + " | ".join(
                    [
                        side,
                        view.get("name", ""),
                        view.get("status", ""),
                        str(view.get("frames", {}).get("count")),
                        str(view.get("frames", {}).get("first_shape_px")),
                        format_optional(view.get("corners", {}).get("area_px2")),
                        format_optional(planned_target.get("center_error_norm")),
                        format_optional(planned_target.get("area_error_fraction")),
                    ]
                )
                + " |"
            )
    if report["failures"]:
        lines.extend(["", "## Failures", ""])
        for item in report["failures"]:
            lines.append(f"- {format_issue(item)}")
    if report["warnings"]:
        lines.extend(["", "## Warnings", ""])
        for item in report["warnings"]:
            lines.append(f"- {format_issue(item)}")
    if report.get("recommended_actions"):
        lines.extend(["", "## Recommended Actions", ""])
        lines.extend(f"- {item}" for item in report["recommended_actions"])
    lines.append("")
    lines.append(
        "Interpretation: preflight only checks capture package structure. Batch validation still checks exposure, rectification, phase contrast, and decode quality."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_issue(item: dict[str, Any]) -> str:
    view = f" view={item['view']}" if item.get("view") else ""
    return f"{item['camera']} {item['check']}{view}: {item['message']}"


def format_optional(value: Any) -> str:
    if value is None:
        return "nan"
    return f"{float(value):.3f}"
