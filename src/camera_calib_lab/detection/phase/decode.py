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
class PhasePhotometricRefinementConfig:
    patch_radius_px: int = 4
    max_residual_rms: float = 0.12
    max_shift_source_px: float = 8.0
    min_points: int = 6


@dataclass(frozen=True)
class MultiFrequencyPhaseDetector:
    id: str = "phase.multifrequency_decode"
    name: str = "Multi-frequency phase decoder"
    target_types: tuple[str, ...] = ("phase_screen",)
    max_decode_error_px: float = 1.0
    photometric_refinement: PhasePhotometricRefinementConfig | None = None

    def detect(self, session: CaptureSession) -> ObservationSet:
        if session.target.target_type != "phase_screen":
            raise ValueError(f"{self.id} requires a phase_screen target")
        views = [
            decode_frame_set(
                frame_set,
                session,
                self.max_decode_error_px,
                photometric_refinement=self.photometric_refinement,
            )
            for frame_set in session.frames
        ]
        image_size = first_image_size(views)
        return ObservationSet(
            observation_id=f"{session.session_id}:{self.id}",
            target_type=session.target.target_type,
            topology=session.topology,
            image_size=image_size,
            views=tuple(views),
            metadata={"detector_id": self.id},
        )


def decode_frame_set(
    frame_set: FrameSet,
    session: CaptureSession,
    max_decode_error_px: float,
    photometric_refinement: PhasePhotometricRefinementConfig | None = None,
) -> ObservationView:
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

    geometry = phase_geometry_for_decode(manifest, frames)
    centers = np.asarray(geometry["centers_px"], dtype=np.float64).reshape(-1, 2)
    phase_reference = np.asarray(geometry.get("phase_reference_px", geometry["centers_px"]), dtype=np.float64).reshape(-1, 2)
    object_points = np.asarray(manifest["geometry"].get("object_points", []), dtype=np.float64).reshape(-1, 3)
    if len(object_points) != len(centers):
        object_points = np.column_stack([phase_reference, np.zeros(len(phase_reference), dtype=np.float64)])
    decoded_phase = decode_phase_centers(frames[:expected_count], centers, phase_reference, target_params)
    if decoded_phase is None:
        return rejected_view(frame_set, "phase sequence could not decode all control points")
    decoded = map_phase_points_to_image(decoded_phase, geometry)
    coarse_error = np.linalg.norm(decoded - centers, axis=1)
    phase_error = np.linalg.norm(decoded_phase - phase_reference, axis=1)
    point_diagnostics = coarse_point_diagnostics(
        centers=centers,
        phase_reference=phase_reference,
        decoded_phase=decoded_phase,
        decoded_image=decoded,
        coarse_error=coarse_error,
        phase_error=phase_error,
    )
    refinement_quality: dict[str, Any] = {}
    if photometric_refinement is not None:
        source_size = source_size_for_refinement(manifest, frames)
        refined = refine_decoded_phase_points(
            frames=frames[:expected_count],
            decoded_phase=decoded_phase,
            geometry=geometry,
            source_size=source_size,
            target_params=target_params,
            config=photometric_refinement,
        )
        refinement_quality = refined["quality"]
        point_diagnostics = merge_point_diagnostics(
            point_diagnostics,
            refined.get("point_diagnostics", []),
        )
        accepted_indices = np.asarray(refined["accepted_indices"], dtype=np.int32)
        mixed_phase = decoded_phase.copy()
        used_indices: list[int] = []
        if len(accepted_indices) > 0:
            refined_phase = np.asarray(refined["phase_points"], dtype=np.float64)
            refined_image = map_phase_points_to_image(refined_phase, geometry)
            refined_error = np.linalg.norm(refined_image - centers[accepted_indices], axis=1)
            coarse_subset_error = coarse_error[accepted_indices]
            use_mask = refined_error <= coarse_subset_error
            for index, use_refined in zip(accepted_indices, use_mask):
                if bool(use_refined):
                    used_indices.append(int(index))
            if used_indices:
                mixed_phase[np.asarray(used_indices, dtype=np.int32)] = refined_phase[use_mask]
            for local_index, original_index in enumerate(accepted_indices.tolist()):
                point_diagnostics[int(original_index)]["photometric_refined_image_px"] = [
                    float(refined_image[local_index, 0]),
                    float(refined_image[local_index, 1]),
                ]
                point_diagnostics[int(original_index)]["photometric_refined_image_error_px"] = float(refined_error[local_index])
                point_diagnostics[int(original_index)]["photometric_selected"] = "refined" if bool(use_mask[local_index]) else "coarse_fallback"
            refinement_quality = {
                **refinement_quality,
                "photometric_used_point_count": int(len(used_indices)),
                "photometric_fallback_point_count": int(len(accepted_indices) - len(used_indices)),
                "photometric_refined_image_error_rms_px": rms([float(value) for value in refined_error.tolist()]),
                "photometric_coarse_subset_error_rms_px": rms([float(value) for value in coarse_subset_error.tolist()]),
            }
        else:
            refinement_quality = {
                **refinement_quality,
                "photometric_used_point_count": 0,
                "photometric_fallback_point_count": 0,
            }
        if len(accepted_indices) < photometric_refinement.min_points:
            return rejected_view(
                frame_set,
                f"photometric refinement accepted {len(accepted_indices)} points, need {photometric_refinement.min_points}",
                quality={
                    "image_size": [int(frames[0].shape[1]), int(frames[0].shape[0])],
                    "manifest": str(manifest_path),
                    "control_point_diagnostics": point_diagnostics,
                    **refinement_quality,
                },
            )
        decoded_phase = mixed_phase[accepted_indices]
        centers = centers[accepted_indices]
        object_points = object_points[accepted_indices]
        phase_reference = phase_reference[accepted_indices]
        decoded = map_phase_points_to_image(decoded_phase, geometry)
        phase_error = np.linalg.norm(decoded_phase - phase_reference, axis=1)
        ids = tuple(int(value) for value in accepted_indices.tolist())
    else:
        ids = tuple(range(len(decoded)))
    error = np.linalg.norm(decoded - centers, axis=1)
    acceptance_threshold = phase_acceptance_threshold_px(
        configured_threshold_px=max_decode_error_px,
        geometry=geometry,
        image_size=(int(frames[0].shape[1]), int(frames[0].shape[0])),
        session_source=session.source,
    )
    coarse_max_error = float(np.max(coarse_error))
    accepted = bool(coarse_max_error <= acceptance_threshold)
    return ObservationView(
        view_id=frame_set.view_id,
        camera_id=frame_set.camera_id,
        frame_paths=frame_set.frame_paths,
        object_points=tuple(tuple(float(coord) for coord in row) for row in object_points.tolist()),
        image_points=tuple((float(row[0]), float(row[1])) for row in decoded.tolist()),
        ids=ids,
        accepted=accepted,
        rejection_reason=(
            None
            if accepted
            else f"phase decode max error {coarse_max_error:.3f}px exceeds gate {acceptance_threshold:.3f}px"
        ),
        quality={
            "point_count": int(len(decoded)),
            "image_size": [int(frames[0].shape[1]), int(frames[0].shape[0])],
            "max_decode_error_px": float(np.max(error)),
            "mean_decode_error_px": float(np.mean(error)),
            "max_coarse_decode_error_px": coarse_max_error,
            "mean_coarse_decode_error_px": float(np.mean(coarse_error)),
            "acceptance_threshold_px": float(acceptance_threshold),
            "max_phase_reference_error_px": float(np.max(phase_error)),
            "mean_phase_reference_error_px": float(np.mean(phase_error)),
            "manifest": str(manifest_path),
            "homography_source": geometry.get("homography_source", "manifest"),
            "control_point_diagnostics": point_diagnostics,
            **refinement_quality,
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


def phase_geometry_for_decode(manifest: dict[str, Any], frames: list[np.ndarray]) -> dict[str, Any]:
    geometry = dict(manifest["geometry"])
    if "source_to_image_homography" in geometry:
        return geometry
    homography, image_quad = infer_source_to_image_homography(frames, manifest)
    if homography is None:
        return geometry
    source_centers = np.asarray(geometry["centers_px"], dtype=np.float64).reshape(-1, 2)
    image_centers = cv2.perspectiveTransform(
        source_centers.reshape(-1, 1, 2).astype(np.float32),
        homography,
    ).reshape(-1, 2)
    return {
        **geometry,
        "phase_reference_px": [[float(x), float(y)] for x, y in source_centers.tolist()],
        "centers_px": [[float(x), float(y)] for x, y in image_centers.tolist()],
        "image_quad_px": [[float(x), float(y)] for x, y in image_quad.tolist()],
        "source_to_image_homography": [[float(value) for value in row] for row in homography.tolist()],
        "homography_source": "inferred_from_phase_sequence",
    }


def phase_acceptance_threshold_px(
    configured_threshold_px: float,
    geometry: dict[str, Any],
    image_size: tuple[int, int],
    session_source: str,
) -> float:
    if session_source == "real" and geometry.get("homography_source") == "inferred_from_phase_sequence":
        image_scale = float(max(image_size))
        inferred_scale = 0.025 if configured_threshold_px <= 1.0 else 0.05
        return max(float(configured_threshold_px), inferred_scale * image_scale)
    return float(configured_threshold_px)


def infer_source_to_image_homography(
    frames: list[np.ndarray],
    manifest: dict[str, Any],
) -> tuple[np.ndarray | None, np.ndarray | None]:
    if not frames:
        return None, None
    source_size = manifest.get("source_size_px") or manifest.get("image_size_px")
    if not isinstance(source_size, list) or len(source_size) != 2:
        return None, None
    source_width, source_height = int(source_size[0]), int(source_size[1])
    image_height, image_width = frames[0].shape[:2]
    image_quad = infer_active_screen_quad(frames)
    if image_quad is None:
        return None, None
    source_quad = np.asarray(
        [
            [0.0, 0.0],
            [float(source_width - 1), 0.0],
            [float(source_width - 1), float(source_height - 1)],
            [0.0, float(source_height - 1)],
        ],
        dtype=np.float32,
    )
    homography = cv2.getPerspectiveTransform(source_quad, image_quad.astype(np.float32))
    if not np.isfinite(homography).all():
        return None, None
    if cv2.contourArea(image_quad.astype(np.float32)) < 0.05 * float(image_width * image_height):
        return None, None
    return homography.astype(np.float64), image_quad.astype(np.float64)


def infer_active_screen_quad(frames: list[np.ndarray], max_width: int = 960) -> np.ndarray | None:
    image_height, image_width = frames[0].shape[:2]
    scale = min(1.0, float(max_width) / float(image_width))
    resized_size = (max(1, int(round(image_width * scale))), max(1, int(round(image_height * scale))))
    max_image: np.ndarray | None = None
    min_image: np.ndarray | None = None
    for frame in frames:
        resized = cv2.resize(frame, resized_size, interpolation=cv2.INTER_AREA) if scale < 1.0 else frame
        max_image = resized.copy() if max_image is None else np.maximum(max_image, resized)
        min_image = resized.copy() if min_image is None else np.minimum(min_image, resized)
    if max_image is None or min_image is None:
        return None
    delta = cv2.subtract(max_image, min_image)
    threshold = max(18.0, float(np.percentile(delta, 75)) * 0.65)
    mask = (delta >= threshold).astype(np.uint8) * 255
    kernel = np.ones((7, 7), dtype=np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
    contours, _hierarchy = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    contour = max(contours, key=cv2.contourArea)
    if cv2.contourArea(contour) < 0.05 * float(resized_size[0] * resized_size[1]):
        return None
    quad = contour_quad(contour)
    if quad is None:
        return None
    if scale < 1.0:
        quad = quad / scale
    return order_quad_points(quad)


def contour_quad(contour: np.ndarray) -> np.ndarray | None:
    perimeter = cv2.arcLength(contour, True)
    for epsilon_fraction in (0.02, 0.03, 0.05, 0.08):
        approx = cv2.approxPolyDP(contour, epsilon_fraction * perimeter, True).reshape(-1, 2).astype(np.float64)
        if len(approx) == 4:
            return approx
    rect = cv2.minAreaRect(contour)
    box = cv2.boxPoints(rect).astype(np.float64)
    return box if len(box) == 4 else None


def order_quad_points(points: np.ndarray) -> np.ndarray:
    ordered = np.zeros((4, 2), dtype=np.float64)
    sums = points.sum(axis=1)
    diffs = points[:, 0] - points[:, 1]
    ordered[0] = points[int(np.argmin(sums))]
    ordered[2] = points[int(np.argmax(sums))]
    ordered[1] = points[int(np.argmax(diffs))]
    ordered[3] = points[int(np.argmin(diffs))]
    return ordered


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
    patch_radius: int = 2,
) -> np.ndarray | None:
    if len(frames) < 2 * phase_steps or phase_steps < 3:
        return None
    x_value = estimate_axis_value(frames[:phase_steps], float(phase_reference[0]), pitch_px, sample_center, patch_radius=patch_radius)
    y_value = estimate_axis_value(
        frames[phase_steps : 2 * phase_steps],
        float(phase_reference[1]),
        pitch_px,
        sample_center,
        patch_radius=patch_radius,
    )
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


def source_size_for_refinement(manifest: dict[str, Any], frames: list[np.ndarray]) -> tuple[int, int]:
    value = manifest.get("source_size_px") or manifest.get("image_size_px")
    if isinstance(value, list) and len(value) == 2:
        return int(value[0]), int(value[1])
    return int(frames[0].shape[1]), int(frames[0].shape[0])


def refine_decoded_phase_points(
    frames: list[np.ndarray],
    decoded_phase: np.ndarray,
    geometry: dict[str, Any],
    source_size: tuple[int, int],
    target_params: dict[str, Any],
    config: PhasePhotometricRefinementConfig,
) -> dict[str, Any]:
    phase_steps = int(target_params.get("phase_steps", 4))
    active_pattern = str(target_params.get("active_pattern", "fringe_xy_multifrequency"))
    high_pitch = float(target_params.get("high_pitch_px", target_params.get("ring_pitch_px", 28.0)))
    if active_pattern == "fringe_xy_multifrequency":
        _low_frames, high_frames = split_multifrequency_fringe_frames(frames, phase_steps)
    else:
        high_frames = frames[: 2 * phase_steps]
    if len(high_frames) != 2 * phase_steps:
        return empty_refinement_quality("missing high-frequency phase frames")
    rectified_frames = rectify_frames_to_source(high_frames, geometry, source_size)
    refined_points = []
    accepted_indices = []
    residuals = []
    shifts = []
    point_diagnostics: list[dict[str, Any]] = []
    rejected = 0
    for index, point in enumerate(decoded_phase):
        point_diagnostic: dict[str, Any] = {
            "id": int(index),
            "photometric_status": "pending",
        }
        estimate = estimate_fringe_xy_point(
            rectified_frames,
            np.asarray(point, dtype=np.float64),
            np.asarray(point, dtype=np.float64),
            high_pitch,
            phase_steps,
            patch_radius=int(config.patch_radius_px),
        )
        if estimate is None:
            rejected += 1
            point_diagnostic["photometric_status"] = "estimate_failed"
            point_diagnostics.append(point_diagnostic)
            continue
        residual = phase_point_residual_rms(rectified_frames, estimate, high_pitch, phase_steps, int(config.patch_radius_px))
        shift = float(np.linalg.norm(estimate - point))
        point_diagnostic.update(
            {
                "photometric_phase_px": [float(estimate[0]), float(estimate[1])],
                "photometric_residual_rms": float(residual),
                "photometric_shift_source_px": float(shift),
            }
        )
        if residual > config.max_residual_rms:
            rejected += 1
            point_diagnostic["photometric_status"] = "residual_reject"
            point_diagnostics.append(point_diagnostic)
            continue
        if shift > config.max_shift_source_px:
            rejected += 1
            point_diagnostic["photometric_status"] = "shift_reject"
            point_diagnostics.append(point_diagnostic)
            continue
        point_diagnostic["photometric_status"] = "accepted"
        point_diagnostics.append(point_diagnostic)
        refined_points.append(estimate)
        accepted_indices.append(index)
        residuals.append(float(residual))
        shifts.append(shift)
    if not refined_points:
        return {
            "phase_points": np.empty((0, 2), dtype=np.float64),
            "accepted_indices": [],
            "quality": {
                **empty_refinement_quality("no points accepted")["quality"],
                "photometric_rejected_point_count": int(rejected),
            },
            "point_diagnostics": point_diagnostics,
        }
    return {
        "phase_points": np.asarray(refined_points, dtype=np.float64),
        "accepted_indices": accepted_indices,
        "point_diagnostics": point_diagnostics,
        "quality": {
            "photometric_refinement_enabled": True,
            "photometric_patch_radius_px": int(config.patch_radius_px),
            "photometric_refined_point_count": int(len(refined_points)),
            "photometric_rejected_point_count": int(rejected),
            "photometric_residual_rms": rms(residuals),
            "photometric_residual_max": max(residuals) if residuals else None,
            "photometric_shift_rms_source_px": rms(shifts),
            "photometric_shift_max_source_px": max(shifts) if shifts else None,
        },
    }


def coarse_point_diagnostics(
    centers: np.ndarray,
    phase_reference: np.ndarray,
    decoded_phase: np.ndarray,
    decoded_image: np.ndarray,
    coarse_error: np.ndarray,
    phase_error: np.ndarray,
) -> list[dict[str, Any]]:
    diagnostics = []
    for index, (center, reference, phase, image, image_error, source_error) in enumerate(
        zip(centers, phase_reference, decoded_phase, decoded_image, coarse_error, phase_error)
    ):
        diagnostics.append(
            {
                "id": int(index),
                "expected_image_px": [float(center[0]), float(center[1])],
                "phase_reference_px": [float(reference[0]), float(reference[1])],
                "coarse_phase_px": [float(phase[0]), float(phase[1])],
                "coarse_image_px": [float(image[0]), float(image[1])],
                "coarse_image_error_px": float(image_error),
                "coarse_phase_reference_error_px": float(source_error),
            }
        )
    return diagnostics


def merge_point_diagnostics(
    base: list[dict[str, Any]],
    updates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged = [dict(row) for row in base]
    for update in updates:
        index = int(update.get("id", -1))
        if 0 <= index < len(merged):
            merged[index].update(update)
    return merged


def empty_refinement_quality(reason: str) -> dict[str, Any]:
    return {
        "phase_points": np.empty((0, 2), dtype=np.float64),
        "accepted_indices": [],
        "quality": {
            "photometric_refinement_enabled": True,
            "photometric_refinement_rejection_reason": reason,
            "photometric_refined_point_count": 0,
            "photometric_rejected_point_count": 0,
            "photometric_residual_rms": None,
        },
    }


def rectify_frames_to_source(
    frames: list[np.ndarray],
    geometry: dict[str, Any],
    source_size: tuple[int, int],
) -> list[np.ndarray]:
    homography = geometry.get("source_to_image_homography")
    if homography is None:
        return frames
    matrix = np.asarray(homography, dtype=np.float64).reshape(3, 3)
    inverse = np.linalg.inv(matrix)
    return [
        cv2.warpPerspective(frame, inverse, source_size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        for frame in frames
    ]


def phase_point_residual_rms(
    frames: list[np.ndarray],
    center: np.ndarray,
    pitch_px: float,
    phase_steps: int,
    patch_radius: int,
) -> float:
    measured = []
    expected = []
    for axis_index, coord in enumerate((float(center[0]), float(center[1]))):
        axis_frames = frames[axis_index * phase_steps : (axis_index + 1) * phase_steps]
        for step, frame in enumerate(axis_frames):
            measured.append(sample_patch_mean(frame, center, patch_radius) / 255.0)
            phase = 2.0 * math.pi * step / phase_steps
            expected.append(0.5 + 0.45 * math.cos((2.0 * math.pi / pitch_px) * coord + phase))
    measured_array = np.asarray(measured, dtype=np.float64)
    expected_array = np.asarray(expected, dtype=np.float64)
    scale, offset = affine_match(expected_array, measured_array)
    residual = measured_array - (scale * expected_array + offset)
    return float(np.sqrt(np.mean(residual * residual)))


def sample_patch_mean(frame: np.ndarray, center: np.ndarray, patch_radius: int) -> float:
    x0 = int(round(float(center[0])))
    y0 = int(round(float(center[1])))
    y_min = max(0, y0 - patch_radius)
    y_max = min(frame.shape[0], y0 + patch_radius + 1)
    x_min = max(0, x0 - patch_radius)
    x_max = min(frame.shape[1], x0 + patch_radius + 1)
    if y_min >= y_max or x_min >= x_max:
        return 0.0
    return float(np.mean(frame[y_min:y_max, x_min:x_max]))


def affine_match(source: np.ndarray, target: np.ndarray) -> tuple[float, float]:
    source_mean = float(np.mean(source))
    target_mean = float(np.mean(target))
    centered_source = source - source_mean
    denom = float(np.dot(centered_source, centered_source))
    if denom <= 1e-12:
        return 1.0, target_mean - source_mean
    scale = float(np.dot(centered_source, target - target_mean) / denom)
    offset = target_mean - scale * source_mean
    return scale, offset


def rms(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.sqrt(np.mean(np.asarray(values, dtype=np.float64) ** 2)))


def rejected_view(frame_set: FrameSet, reason: str, quality: dict[str, Any] | None = None) -> ObservationView:
    return ObservationView(
        view_id=frame_set.view_id,
        camera_id=frame_set.camera_id,
        frame_paths=frame_set.frame_paths,
        object_points=(),
        image_points=(),
        ids=(),
        accepted=False,
        rejection_reason=reason,
        quality={} if quality is None else quality,
    )


register_detector(MultiFrequencyPhaseDetector())
register_detector(
    MultiFrequencyPhaseDetector(
        id="phase.multifrequency_decode.relaxed",
        name="Multi-frequency phase decoder with relaxed gate",
        max_decode_error_px=3.0,
    )
)
register_detector(
    MultiFrequencyPhaseDetector(
        id="phase.multifrequency_decode.photometric_refined",
        name="Multi-frequency phase decoder with source-space photometric refinement",
        photometric_refinement=PhasePhotometricRefinementConfig(),
    )
)
