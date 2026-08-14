from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.capture.phase_quality import audit_phase_photometric_session, should_auto_phase_photometric_audit
from camera_calib_lab.detection.phase.decode import (
    phase_geometry_for_decode,
    phase_manifest_path,
    read_phase_frames,
)
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.io.session_io import read_capture_session
from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry


def run_phase_debug(
    session_path: Path,
    output_dir: Path,
    detector_id: str = "",
    method_id: str = "",
) -> dict[str, Any]:
    load_builtin_plugins()
    session = read_capture_session(session_path)
    if session.target.target_type != "phase_screen":
        raise ValueError("phase debug requires a phase_screen session")
    resolved_method = method_id or None
    if method_id:
        method = method_registry.get(method_id)
        detector_id = method.detector_id
    detector_id = detector_id or "phase.multifrequency_decode"
    detector = detector_registry.get(detector_id)
    output_dir.mkdir(parents=True, exist_ok=True)

    phase_audit = audit_phase_photometric_session(session) if should_auto_phase_photometric_audit(session) else None
    observations = detector.detect(session)
    write_json(output_dir / "observations.json", observations.to_json_dict())
    if phase_audit is not None:
        write_json(output_dir / "phase_photometric_audit.json", phase_audit)

    view_artifacts = []
    observations_by_key = {(view.camera_id, view.view_id): view for view in observations.views}
    for frame_set in session.frames:
        view = observations_by_key.get((frame_set.camera_id, frame_set.view_id))
        if view is None:
            continue
        manifest_path = phase_manifest_path(frame_set)
        if manifest_path is None:
            continue
        frames = read_phase_frames(frame_set, manifest_path.parent)
        if not frames:
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        geometry = phase_geometry_for_decode(manifest, frames)
        prefix = f"{frame_set.camera_id}_{frame_set.view_id}"
        overlay_path = output_dir / f"{prefix}_overlay.png"
        delta_path = output_dir / f"{prefix}_delta.png"
        write_phase_overlay(overlay_path, frames, geometry, view.quality)
        write_phase_delta(delta_path, frames)
        view_artifacts.append(
            {
                "camera_id": frame_set.camera_id,
                "view_id": frame_set.view_id,
                "accepted": bool(view.accepted),
                "rejection_reason": view.rejection_reason,
                "overlay": str(overlay_path),
                "delta": str(delta_path),
                "quality": view.quality,
                "manifest": str(manifest_path),
                "geometry_keys": sorted(geometry.keys()),
            }
        )

    payload = {
        "schema_version": 1,
        "status": "ready" if observations.accepted_views() else "partial",
        "session": str(session_path),
        "method": resolved_method,
        "detector": detector_id,
        "view_count": len(observations.views),
        "accepted_view_count": len(observations.accepted_views()),
        "observations": str(output_dir / "observations.json"),
        "phase_photometric_audit": None if phase_audit is None else str(output_dir / "phase_photometric_audit.json"),
        "views": view_artifacts,
    }
    write_json(output_dir / "phase_debug.json", payload)
    return payload


def write_phase_delta(path: Path, frames: list[np.ndarray]) -> None:
    maximum = np.maximum.reduce(frames)
    minimum = np.minimum.reduce(frames)
    delta = cv2.subtract(maximum, minimum)
    if not cv2.imwrite(str(path), delta):
        raise RuntimeError(f"failed to write phase delta image: {path}")


def write_phase_overlay(
    path: Path,
    frames: list[np.ndarray],
    geometry: dict[str, Any],
    quality: dict[str, Any],
) -> None:
    base = np.maximum.reduce(frames)
    overlay = cv2.cvtColor(base, cv2.COLOR_GRAY2BGR)
    draw_quad(overlay, geometry.get("image_quad_px"), color=(255, 255, 0), thickness=3)
    for row in quality.get("control_point_diagnostics", []):
        draw_control_point(overlay, row)
    legend = [
        "yellow=expected",
        "orange=coarse",
        "green=refined used",
        "red=rejected/fallback",
    ]
    for index, text in enumerate(legend):
        cv2.putText(
            overlay,
            text,
            (18, 28 + 24 * index),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(path), overlay):
        raise RuntimeError(f"failed to write phase debug overlay: {path}")


def draw_quad(image: np.ndarray, points: Any, color: tuple[int, int, int], thickness: int) -> None:
    if not isinstance(points, list) or len(points) != 4:
        return
    pts = np.asarray(points, dtype=np.int32).reshape(-1, 1, 2)
    cv2.polylines(image, [pts], isClosed=True, color=color, thickness=thickness, lineType=cv2.LINE_AA)


def draw_control_point(image: np.ndarray, row: dict[str, Any]) -> None:
    expected = point_from_row(row, "expected_image_px")
    coarse = point_from_row(row, "coarse_image_px")
    refined = point_from_row(row, "photometric_refined_image_px")
    selected = str(row.get("photometric_selected", ""))
    status = str(row.get("photometric_status", ""))
    if expected is not None:
        cv2.circle(image, expected, 7, (0, 255, 255), 2, lineType=cv2.LINE_AA)
        cv2.putText(image, str(row.get("id", "")), (expected[0] + 7, expected[1] - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1, cv2.LINE_AA)
    if coarse is not None:
        cv2.drawMarker(image, coarse, (0, 165, 255), markerType=cv2.MARKER_CROSS, markerSize=16, thickness=2, line_type=cv2.LINE_AA)
        if expected is not None:
            cv2.line(image, expected, coarse, (0, 165, 255), 1, lineType=cv2.LINE_AA)
    if refined is not None:
        color = (0, 255, 0) if selected == "refined" else (0, 0, 255)
        cv2.drawMarker(image, refined, color, markerType=cv2.MARKER_TILTED_CROSS, markerSize=16, thickness=2, line_type=cv2.LINE_AA)
        if expected is not None:
            cv2.line(image, expected, refined, color, 1, lineType=cv2.LINE_AA)
    elif status and status != "accepted" and expected is not None:
        cv2.circle(image, expected, 10, (0, 0, 255), 1, lineType=cv2.LINE_AA)


def point_from_row(row: dict[str, Any], key: str) -> tuple[int, int] | None:
    value = row.get(key)
    if not isinstance(value, list) or len(value) != 2:
        return None
    return int(round(float(value[0]))), int(round(float(value[1])))
