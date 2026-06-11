from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.observations import ObservationSet, ObservationView
from camera_calib_lab.contracts.session import CaptureSession, FrameSet
from camera_calib_lab.registries.detectors import register_detector
from camera_calib_lab.targets.phase.schema import expected_frame_count, split_multifrequency_fringe_frames


@dataclass(frozen=True)
class MultiFrequencyPhaseDetector:
    id: str = "phase.multifrequency_decode"
    name: str = "Multi-frequency phase decoder"
    target_types: tuple[str, ...] = ("phase_screen",)
    max_decode_error_px: float = 1.0

    def detect(self, session: CaptureSession) -> ObservationSet:
        if session.target.target_type != "phase_screen":
            raise ValueError(f"{self.id} requires a phase_screen target")
        views = [decode_frame_set(frame_set, session, self.max_decode_error_px) for frame_set in session.frames]
        image_size = first_image_size(views)
        return ObservationSet(
            observation_id=f"{session.session_id}:{self.id}",
            target_type=session.target.target_type,
            topology=session.topology,
            image_size=image_size,
            views=tuple(views),
            metadata={"detector_id": self.id},
        )


def decode_frame_set(frame_set: FrameSet, session: CaptureSession, max_decode_error_px: float) -> ObservationView:
    manifest_path = phase_manifest_path(frame_set)
    if manifest_path is None:
        return rejected_view(frame_set, "missing phase manifest path")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    frames = read_phase_frames(frame_set, manifest_path.parent)
    if not frames:
        return rejected_view(frame_set, "missing readable phase frames")
    target_params = {**session.target.parameters, **manifest.get("target", {}).get("parameters", {})}
    active_pattern = str(target_params.get("active_pattern", "fringe_xy_multifrequency"))
    phase_steps = int(target_params.get("phase_steps", 4))
    expected_count = expected_frame_count(active_pattern, phase_steps)
    if len(frames) < expected_count:
        return rejected_view(frame_set, f"need {expected_count} phase frames, got {len(frames)}")

    geometry = manifest["geometry"]
    centers = np.asarray(geometry["centers_px"], dtype=np.float64).reshape(-1, 2)
    phase_reference = np.asarray(geometry.get("phase_reference_px", geometry["centers_px"]), dtype=np.float64).reshape(-1, 2)
    object_points = np.asarray(manifest["geometry"].get("object_points", []), dtype=np.float64).reshape(-1, 3)
    if len(object_points) != len(centers):
        object_points = np.column_stack([centers, np.zeros(len(centers), dtype=np.float64)])
    decoded_phase = decode_phase_centers(frames[:expected_count], centers, phase_reference, target_params)
    if decoded_phase is None:
        return rejected_view(frame_set, "phase sequence could not decode all control points")
    decoded = map_phase_points_to_image(decoded_phase, geometry)
    error = np.linalg.norm(decoded - centers, axis=1)
    phase_error = np.linalg.norm(decoded_phase - phase_reference, axis=1)
    accepted = bool(float(np.max(error)) <= max_decode_error_px)
    return ObservationView(
        view_id=frame_set.view_id,
        camera_id=frame_set.camera_id,
        frame_paths=frame_set.frame_paths,
        object_points=tuple(tuple(float(coord) for coord in row) for row in object_points.tolist()),
        image_points=tuple((float(row[0]), float(row[1])) for row in decoded.tolist()),
        ids=tuple(range(len(decoded))),
        accepted=accepted,
        rejection_reason=None if accepted else f"phase decode max error {float(np.max(error)):.3f}px exceeds gate",
        quality={
            "point_count": int(len(decoded)),
            "image_size": [int(frames[0].shape[1]), int(frames[0].shape[0])],
            "max_decode_error_px": float(np.max(error)),
            "mean_decode_error_px": float(np.mean(error)),
            "max_phase_reference_error_px": float(np.max(phase_error)),
            "mean_phase_reference_error_px": float(np.mean(phase_error)),
            "manifest": str(manifest_path),
        },
    )


def phase_manifest_path(frame_set: FrameSet) -> Path | None:
    value = frame_set.metadata.get("phase_manifest")
    if value:
        return Path(str(value))
    for path in frame_set.frame_paths:
        candidate = path.parent.parent / "manifest.json"
        if candidate.exists():
            return candidate
    return None


def read_phase_frames(frame_set: FrameSet, asset_root: Path) -> list[np.ndarray]:
    frames = []
    for path in frame_set.frame_paths:
        frame_path = path if path.is_absolute() or path.exists() else asset_root / path
        image = cv2.imread(str(frame_path), cv2.IMREAD_GRAYSCALE)
        if image is None:
            return []
        frames.append(image)
    return frames


def decode_phase_centers(
    frames: list[np.ndarray],
    sample_centers: np.ndarray,
    phase_reference_centers: np.ndarray,
    target_params: dict[str, Any],
) -> np.ndarray | None:
    active_pattern = str(target_params.get("active_pattern", "fringe_xy_multifrequency"))
    phase_steps = int(target_params.get("phase_steps", 4))
    high_pitch = float(target_params.get("high_pitch_px", target_params.get("ring_pitch_px", 28.0)))
    low_pitch = high_pitch * float(target_params.get("low_frequency_multiplier", 4.0))
    decoded = []
    if active_pattern == "fringe_xy_multifrequency":
        low_frames, high_frames = split_multifrequency_fringe_frames(frames, phase_steps)
        for sample_center, phase_reference in zip(sample_centers, phase_reference_centers):
            low = estimate_fringe_xy_point(low_frames, sample_center, phase_reference, low_pitch, phase_steps)
            if low is None:
                return None
            high = estimate_fringe_xy_point(high_frames, sample_center, low, high_pitch, phase_steps)
            if high is None:
                return None
            decoded.append(high)
    elif active_pattern == "fringe_xy":
        for sample_center, phase_reference in zip(sample_centers, phase_reference_centers):
            estimate = estimate_fringe_xy_point(frames, sample_center, phase_reference, high_pitch, phase_steps)
            if estimate is None:
                return None
            decoded.append(estimate)
    else:
        raise ValueError(f"unsupported phase pattern: {active_pattern}")
    return np.asarray(decoded, dtype=np.float64)


def estimate_fringe_xy_point(
    frames: list[np.ndarray],
    sample_center: np.ndarray,
    phase_reference: np.ndarray,
    pitch_px: float,
    phase_steps: int,
) -> np.ndarray | None:
    if len(frames) < 2 * phase_steps or phase_steps < 3:
        return None
    x_value = estimate_axis_value(frames[:phase_steps], float(phase_reference[0]), pitch_px, sample_center)
    y_value = estimate_axis_value(frames[phase_steps : 2 * phase_steps], float(phase_reference[1]), pitch_px, sample_center)
    if x_value is None or y_value is None:
        return None
    return np.asarray([x_value, y_value], dtype=np.float64)


def estimate_axis_value(
    frames: list[np.ndarray],
    initial_value: float,
    pitch_px: float,
    initial_center: np.ndarray,
    patch_radius: int = 2,
) -> float | None:
    stack = np.stack([frame.astype(np.float64) / 255.0 for frame in frames], axis=0)
    x0 = int(round(float(initial_center[0])))
    y0 = int(round(float(initial_center[1])))
    y_min = max(0, y0 - patch_radius)
    y_max = min(stack.shape[1], y0 + patch_radius + 1)
    x_min = max(0, x0 - patch_radius)
    x_max = min(stack.shape[2], x0 + patch_radius + 1)
    if y_min >= y_max or x_min >= x_max:
        return None
    patch = stack[:, y_min:y_max, x_min:x_max].mean(axis=(1, 2))
    phases = np.asarray([2.0 * math.pi * index / len(frames) for index in range(len(frames))], dtype=np.float64)
    phasor = complex(np.sum(patch * np.exp(-1j * phases)))
    if abs(phasor) <= 1e-9:
        return None
    wrapped = (float(np.angle(phasor)) / (2.0 * math.pi / pitch_px)) % pitch_px
    return unwrap_periodic_value(wrapped, initial_value, pitch_px)


def unwrap_periodic_value(wrapped: float, initial_value: float, pitch_px: float) -> float:
    period_shift = round((initial_value - wrapped) / pitch_px)
    return float(wrapped + period_shift * pitch_px)


def map_phase_points_to_image(decoded_phase: np.ndarray, geometry: dict[str, Any]) -> np.ndarray:
    homography = geometry.get("source_to_image_homography")
    if homography is None:
        return decoded_phase
    matrix = np.asarray(homography, dtype=np.float64).reshape(3, 3)
    points = cv2.perspectiveTransform(decoded_phase.reshape(-1, 1, 2).astype(np.float32), matrix).reshape(-1, 2)
    return points.astype(np.float64)


def first_image_size(views: list[ObservationView]) -> tuple[int, int]:
    for view in views:
        size = view.quality.get("image_size")
        if isinstance(size, list) and len(size) == 2:
            return int(size[0]), int(size[1])
    return (0, 0)


def rejected_view(frame_set: FrameSet, reason: str) -> ObservationView:
    return ObservationView(
        view_id=frame_set.view_id,
        camera_id=frame_set.camera_id,
        frame_paths=frame_set.frame_paths,
        object_points=(),
        image_points=(),
        ids=(),
        accepted=False,
        rejection_reason=reason,
    )


register_detector(MultiFrequencyPhaseDetector())
register_detector(
    MultiFrequencyPhaseDetector(
        id="phase.multifrequency_decode.relaxed",
        name="Multi-frequency phase decoder with relaxed gate",
        max_decode_error_px=3.0,
    )
)
