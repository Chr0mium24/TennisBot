from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.session import CaptureSession, FrameSet


@dataclass(frozen=True)
class PhasePhotometricAuditConfig:
    black_clip_value: int = 3
    white_clip_value: int = 252
    max_black_clip_pct: float = 1.0
    max_white_clip_pct: float = 0.5
    max_group_mean_range: float = 8.0

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "black_clip_value": int(self.black_clip_value),
            "white_clip_value": int(self.white_clip_value),
            "max_black_clip_pct": float(self.max_black_clip_pct),
            "max_white_clip_pct": float(self.max_white_clip_pct),
            "max_group_mean_range": float(self.max_group_mean_range),
        }


DEFAULT_PHASE_PHOTOMETRIC_AUDIT_CONFIG = PhasePhotometricAuditConfig()


def audit_phase_photometric_session(
    session: CaptureSession,
    config: PhasePhotometricAuditConfig = DEFAULT_PHASE_PHOTOMETRIC_AUDIT_CONFIG,
) -> dict[str, Any]:
    if session.target.target_type != "phase_screen":
        return {
            "schema_version": 1,
            "audit_id": f"{session.session_id}:phase_photometric_audit",
            "status": "blocked",
            "session_id": session.session_id,
            "target": session.target.to_json_dict(),
            "reason": f"phase photometric audit requires phase_screen, got {session.target.target_type}",
            "views": [],
        }

    views = [audit_phase_frame_set(frame_set, session, config) for frame_set in session.frames]
    gates = aggregate_gates(views, config)
    status = audit_status(gates, views)
    return {
        "schema_version": 1,
        "audit_id": f"{session.session_id}:phase_photometric_audit",
        "status": status,
        "session_id": session.session_id,
        "topology": session.topology,
        "target": session.target.to_json_dict(),
        "thresholds": config.to_json_dict(),
        "frame_set_count": len(session.frames),
        "summary": audit_summary(views, gates),
        "gates": gates,
        "views": views,
        "recommendations": audit_recommendations(gates),
    }


def audit_phase_frame_set(
    frame_set: FrameSet,
    session: CaptureSession,
    config: PhasePhotometricAuditConfig,
) -> dict[str, Any]:
    frame_records = []
    for index, path in enumerate(frame_set.frame_paths):
        record = audit_phase_frame(index, Path(path), config)
        frame_records.append(record)
        record.pop("_image", None)
    groups = phase_frame_groups(frame_records, session)
    view_gates = view_gates_for_records(frame_records, groups, config)
    return {
        "view_id": frame_set.view_id,
        "camera_id": frame_set.camera_id,
        "frame_role": frame_set.frame_role,
        "status": "ready" if all(gate["accepted"] for gate in view_gates) else "partial",
        "frame_count": len(frame_records),
        "image_size": first_image_size(frame_records),
        "per_frame": frame_records,
        "groups": groups,
        "gates": view_gates,
    }


def audit_phase_frame(index: int, path: Path, config: PhasePhotometricAuditConfig) -> dict[str, Any]:
    exists = path.exists()
    image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE) if exists else None
    if image is None:
        return {
            "index": int(index),
            "path": str(path),
            "exists": bool(exists),
            "readable": False,
            "image_size": None,
            "_image": None,
        }
    percentiles = np.percentile(image, [1, 5, 50, 95, 99]).astype(float)
    return {
        "index": int(index),
        "path": str(path),
        "exists": True,
        "readable": True,
        "image_size": [int(image.shape[1]), int(image.shape[0])],
        "min": int(np.min(image)),
        "max": int(np.max(image)),
        "mean": float(np.mean(image)),
        "std": float(np.std(image)),
        "p1": float(percentiles[0]),
        "p5": float(percentiles[1]),
        "p50": float(percentiles[2]),
        "p95": float(percentiles[3]),
        "p99": float(percentiles[4]),
        "black_clip_pct": float(np.mean(image <= int(config.black_clip_value)) * 100.0),
        "white_clip_pct": float(np.mean(image >= int(config.white_clip_value)) * 100.0),
        "_image": image,
    }


def phase_frame_groups(frame_records: list[dict[str, Any]], session: CaptureSession) -> list[dict[str, Any]]:
    phase_steps = int(session.target.parameters.get("phase_steps", 4))
    active_pattern = str(session.target.parameters.get("active_pattern", "fringe_xy_multifrequency"))
    if active_pattern == "fringe_xy_multifrequency":
        group_defs = (
            ("low_x", 0, phase_steps),
            ("low_y", phase_steps, 2 * phase_steps),
            ("high_x", 2 * phase_steps, 3 * phase_steps),
            ("high_y", 3 * phase_steps, 4 * phase_steps),
        )
    else:
        group_defs = (
            ("x", 0, phase_steps),
            ("y", phase_steps, 2 * phase_steps),
        )
    groups = []
    for role, start, end in group_defs:
        records = [record for record in frame_records[start:end] if record.get("readable")]
        means = [float(record["mean"]) for record in records]
        stds = [float(record["std"]) for record in records]
        black = [float(record["black_clip_pct"]) for record in records]
        white = [float(record["white_clip_pct"]) for record in records]
        groups.append(
            {
                "role": role,
                "frame_indices": [int(record["index"]) for record in records],
                "frame_count": len(records),
                "mean_min": min(means) if means else None,
                "mean_max": max(means) if means else None,
                "mean_range": (max(means) - min(means)) if means else None,
                "std_min": min(stds) if stds else None,
                "std_max": max(stds) if stds else None,
                "std_range": (max(stds) - min(stds)) if stds else None,
                "black_clip_max_pct": max(black) if black else None,
                "white_clip_max_pct": max(white) if white else None,
            }
        )
    return groups


def view_gates_for_records(
    frame_records: list[dict[str, Any]],
    groups: list[dict[str, Any]],
    config: PhasePhotometricAuditConfig,
) -> list[dict[str, Any]]:
    readable = [record for record in frame_records if record.get("readable")]
    black_values = [float(record["black_clip_pct"]) for record in readable]
    white_values = [float(record["white_clip_pct"]) for record in readable]
    group_ranges = [float(group["mean_range"]) for group in groups if group.get("mean_range") is not None]
    return [
        gate("all_frames_readable", len(readable) == len(frame_records) and bool(frame_records), len(readable), len(frame_records)),
        gate(
            "white_clip_ok",
            max(white_values, default=100.0) <= config.max_white_clip_pct,
            max(white_values, default=None),
            config.max_white_clip_pct,
        ),
        gate(
            "black_clip_ok",
            max(black_values, default=100.0) <= config.max_black_clip_pct,
            max(black_values, default=None),
            config.max_black_clip_pct,
        ),
        gate(
            "group_mean_stability_ok",
            max(group_ranges, default=0.0) <= config.max_group_mean_range,
            max(group_ranges, default=None),
            config.max_group_mean_range,
        ),
    ]


def aggregate_gates(views: list[dict[str, Any]], config: PhasePhotometricAuditConfig) -> list[dict[str, Any]]:
    frame_records = [record for view in views for record in view.get("per_frame", [])]
    readable = [record for record in frame_records if record.get("readable")]
    black_values = [float(record["black_clip_pct"]) for record in readable]
    white_values = [float(record["white_clip_pct"]) for record in readable]
    group_ranges = [
        float(group["mean_range"])
        for view in views
        for group in view.get("groups", [])
        if group.get("mean_range") is not None
    ]
    return [
        gate("has_phase_views", bool(views), len(views), ">=1"),
        gate("all_frames_readable", len(readable) == len(frame_records) and bool(frame_records), len(readable), len(frame_records)),
        gate(
            "white_clip_ok",
            max(white_values, default=100.0) <= config.max_white_clip_pct,
            max(white_values, default=None),
            config.max_white_clip_pct,
        ),
        gate(
            "black_clip_ok",
            max(black_values, default=100.0) <= config.max_black_clip_pct,
            max(black_values, default=None),
            config.max_black_clip_pct,
        ),
        gate(
            "group_mean_stability_ok",
            max(group_ranges, default=0.0) <= config.max_group_mean_range,
            max(group_ranges, default=None),
            config.max_group_mean_range,
        ),
    ]


def gate(name: str, accepted: bool, value: Any, threshold: Any) -> dict[str, Any]:
    return {
        "name": name,
        "accepted": bool(accepted),
        "value": value,
        "threshold": threshold,
    }


def audit_status(gates: list[dict[str, Any]], views: list[dict[str, Any]]) -> str:
    readable_frame_count = sum(
        1
        for view in views
        for record in view.get("per_frame", [])
        if isinstance(record, dict) and record.get("readable")
    )
    if not views or readable_frame_count == 0:
        return "blocked"
    return "ready" if all(gate_item["accepted"] for gate_item in gates) else "partial"


def audit_summary(views: list[dict[str, Any]], gates: list[dict[str, Any]]) -> dict[str, Any]:
    frame_records = [record for view in views for record in view.get("per_frame", [])]
    readable = [record for record in frame_records if record.get("readable")]
    means = [float(record["mean"]) for record in readable]
    black = [float(record["black_clip_pct"]) for record in readable]
    white = [float(record["white_clip_pct"]) for record in readable]
    group_ranges = [
        float(group["mean_range"])
        for view in views
        for group in view.get("groups", [])
        if group.get("mean_range") is not None
    ]
    return {
        "frame_count": len(frame_records),
        "readable_frame_count": len(readable),
        "white_clip_max_pct": max(white) if white else None,
        "black_clip_max_pct": max(black) if black else None,
        "mean_min": min(means) if means else None,
        "mean_max": max(means) if means else None,
        "mean_range": (max(means) - min(means)) if means else None,
        "group_mean_range_max": max(group_ranges) if group_ranges else None,
        "failed_gate_count": sum(1 for gate_item in gates if not gate_item["accepted"]),
    }


def audit_recommendations(gates: list[dict[str, Any]]) -> list[str]:
    failed = {str(gate_item["name"]) for gate_item in gates if not gate_item["accepted"]}
    recommendations = []
    if "white_clip_ok" in failed:
        recommendations.append("Reduce display brightness, exposure, or gain until white clipping is near zero.")
    if "black_clip_ok" in failed:
        recommendations.append("Increase exposure, gain, or display brightness until black clipping is near zero.")
    if "group_mean_stability_ok" in failed:
        recommendations.append("Lock auto exposure/gain and verify phase-step brightness is stable within each group.")
    if "all_frames_readable" in failed:
        recommendations.append("Recapture the phase sequence or repair missing/unreadable frame paths.")
    return recommendations


def first_image_size(frame_records: list[dict[str, Any]]) -> list[int] | None:
    for record in frame_records:
        image_size = record.get("image_size")
        if isinstance(image_size, list):
            return [int(image_size[0]), int(image_size[1])]
    return None


def should_auto_phase_photometric_audit(session: CaptureSession) -> bool:
    return session.target.target_type == "phase_screen" and session.source == "real"
