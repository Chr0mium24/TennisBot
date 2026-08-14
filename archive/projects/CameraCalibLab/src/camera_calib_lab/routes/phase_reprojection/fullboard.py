from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.phase_route import PhaseFullBoardPhotometricResult
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.detection.phase.photometric import (
    CandidateImagingModel,
    apply_candidate_psf,
    encode_candidate_frame,
    linearize_candidate_frame,
)


@dataclass(frozen=True)
class PhaseFullBoardPhotometricConfig:
    route_id: str = "phase_fullboard_photometric_route"
    seed: int = 20260612
    image_size: tuple[int, int] = (640, 360)
    board_size_px: tuple[int, int] = (360, 240)
    cols: int = 6
    rows: int = 4
    margin_px: float = 36.0
    pitch_px: float = 18.0
    coarse_corner_noise_px: float = 4.0
    residual_stride: int = 3
    optimization_steps_px: tuple[float, ...] = (3.0, 1.0, 0.35, 0.12)
    observed_imaging: CandidateImagingModel = field(
        default_factory=lambda: CandidateImagingModel(
            name="elliptic:3.5",
            defocus_radius_px=3.5,
            defocus_ellipticity=0.62,
            defocus_angle_deg=28.0,
            gamma=2.2,
            exposure=0.9,
        )
    )
    fit_imaging_candidates: tuple[CandidateImagingModel, ...] = field(
        default_factory=lambda: (
            CandidateImagingModel(name="simple:0"),
            CandidateImagingModel(
                name="elliptic:3.5",
                defocus_radius_px=3.5,
                defocus_ellipticity=0.62,
                defocus_angle_deg=28.0,
                gamma=2.2,
                exposure=0.9,
            ),
        )
    )
    max_grid_validation_image_rms_px: float = 0.50


def run_phase_fullboard_photometric_route(
    config: PhaseFullBoardPhotometricConfig,
    method_id: str,
) -> PhaseFullBoardPhotometricResult:
    rng = np.random.default_rng(config.seed)
    board_texture = render_fullboard_texture(config.board_size_px, config.pitch_px)
    board_points = board_control_points(config)
    board_corners = board_corner_points(config.board_size_px)
    truth_corners = truth_image_corners(config)
    observed_frame = predict_fullboard_frame(board_texture, board_corners, truth_corners, config.image_size, config.observed_imaging)
    coarse_corners = truth_corners + rng.normal(0.0, config.coarse_corner_noise_px, size=truth_corners.shape)
    coarse_metrics = fullboard_geometry_metrics(board_points, board_corners, truth_corners, coarse_corners)
    coarse_residual = fullboard_residual_rms(
        observed_frame=observed_frame,
        board_texture=board_texture,
        board_corners=board_corners,
        image_corners=coarse_corners,
        image_size=config.image_size,
        candidate=config.fit_imaging_candidates[0],
        stride=config.residual_stride,
    )

    if method_id == "phase.mono.photometric_candidate_reprojection":
        candidate_payloads = optimize_fullboard_candidates(
            config=config,
            observed_frame=observed_frame,
            board_texture=board_texture,
            board_points=board_points,
            board_corners=board_corners,
            truth_corners=truth_corners,
            coarse_corners=coarse_corners,
        )
        selected = min(candidate_payloads, key=lambda item: float(item["metrics"]["fullboard_residual_rms"]))
        optimized_corners = np.asarray(selected["optimized_corners_px"], dtype=np.float64)
        selected_candidate = str(selected["candidate"])
    else:
        candidate_payloads = []
        selected = None
        optimized_corners = coarse_corners
        selected_candidate = None

    optimized_metrics = fullboard_geometry_metrics(board_points, board_corners, truth_corners, optimized_corners)
    residual_candidate = candidate_by_name(config.fit_imaging_candidates, selected_candidate) or config.fit_imaging_candidates[0]
    optimized_residual = fullboard_residual_rms(
        observed_frame=observed_frame,
        board_texture=board_texture,
        board_corners=board_corners,
        image_corners=optimized_corners,
        image_size=config.image_size,
        candidate=residual_candidate,
        stride=config.residual_stride,
    )
    metrics = {
        "coarse_center_rms_px": coarse_metrics["center_rms_px"],
        "coarse_corner_rms_px": coarse_metrics["corner_rms_px"],
        "coarse_residual_rms": coarse_residual,
        "fullboard_center_rms_px": optimized_metrics["center_rms_px"],
        "fullboard_corner_rms_px": optimized_metrics["corner_rms_px"],
        "fullboard_residual_rms": optimized_residual,
        "grid_validation_image_rms_px": optimized_metrics["center_rms_px"],
        "center_improvement_ratio": safe_ratio(optimized_metrics["center_rms_px"], coarse_metrics["center_rms_px"]),
        "corner_improvement_ratio": safe_ratio(optimized_metrics["corner_rms_px"], coarse_metrics["corner_rms_px"]),
        "residual_improvement_ratio": safe_ratio(optimized_residual, coarse_residual),
    }
    gates = fullboard_gates(metrics, config.max_grid_validation_image_rms_px)
    accepted = all(gate["accepted"] for gate in gates)
    return PhaseFullBoardPhotometricResult(
        route_id=config.route_id,
        method_id=method_id,
        status=ArtifactStatus.READY if accepted else ArtifactStatus.PARTIAL,
        accepted=accepted,
        image_size=config.image_size,
        board_size_px=config.board_size_px,
        coarse_corners_px=points_tuple(coarse_corners),
        optimized_corners_px=points_tuple(optimized_corners),
        truth_corners_px=points_tuple(truth_corners),
        metrics=metrics,
        selected_candidate=selected_candidate,
        candidates=tuple(candidate_payloads),
        gates=tuple(gates),
    )


def optimize_fullboard_candidates(
    config: PhaseFullBoardPhotometricConfig,
    observed_frame: np.ndarray,
    board_texture: np.ndarray,
    board_points: np.ndarray,
    board_corners: np.ndarray,
    truth_corners: np.ndarray,
    coarse_corners: np.ndarray,
) -> list[dict[str, Any]]:
    payloads = []
    for candidate in config.fit_imaging_candidates:
        optimized = optimize_corners_by_residual(
            observed_frame=observed_frame,
            board_texture=board_texture,
            board_corners=board_corners,
            initial_corners=coarse_corners,
            image_size=config.image_size,
            candidate=candidate,
            stride=config.residual_stride,
            steps=config.optimization_steps_px,
        )
        metrics = fullboard_geometry_metrics(board_points, board_corners, truth_corners, optimized)
        metrics["fullboard_residual_rms"] = fullboard_residual_rms(
            observed_frame=observed_frame,
            board_texture=board_texture,
            board_corners=board_corners,
            image_corners=optimized,
            image_size=config.image_size,
            candidate=candidate,
            stride=config.residual_stride,
        )
        payloads.append(
            {
                "candidate": candidate.name,
                "candidate_model": candidate.__dict__,
                "optimized_corners_px": optimized.tolist(),
                "metrics": metrics,
            }
        )
    return payloads


def optimize_corners_by_residual(
    observed_frame: np.ndarray,
    board_texture: np.ndarray,
    board_corners: np.ndarray,
    initial_corners: np.ndarray,
    image_size: tuple[int, int],
    candidate: CandidateImagingModel,
    stride: int,
    steps: tuple[float, ...],
) -> np.ndarray:
    corners = initial_corners.astype(np.float64).copy()
    best = fullboard_residual_rms(
        observed_frame=observed_frame,
        board_texture=board_texture,
        board_corners=board_corners,
        image_corners=corners,
        image_size=image_size,
        candidate=candidate,
        stride=stride,
    )
    for step in steps:
        improved = True
        passes = 0
        while improved and passes < 2:
            improved = False
            passes += 1
            for corner_index in range(4):
                for axis in range(2):
                    for direction in (-1.0, 1.0):
                        trial = corners.copy()
                        trial[corner_index, axis] += direction * float(step)
                        residual = fullboard_residual_rms(
                            observed_frame=observed_frame,
                            board_texture=board_texture,
                            board_corners=board_corners,
                            image_corners=trial,
                            image_size=image_size,
                            candidate=candidate,
                            stride=stride,
                        )
                        if residual + 1e-12 < best:
                            best = residual
                            corners = trial
                            improved = True
    return corners


def render_fullboard_texture(board_size_px: tuple[int, int], pitch_px: float) -> np.ndarray:
    width, height = board_size_px
    y, x = np.mgrid[0:height, 0:width].astype(np.float64)
    omega = 2.0 * np.pi / float(pitch_px)
    envelope = 0.85 + 0.15 * np.cos(2.0 * np.pi * (x / max(width, 1) - y / max(height, 1)))
    texture = 0.50 + 0.22 * np.cos(omega * x) + 0.22 * np.cos(omega * y + 0.7)
    texture = 0.5 + (texture - 0.5) * envelope
    return np.clip(texture, 0.0, 1.0).astype(np.float64)


def predict_fullboard_frame(
    board_texture: np.ndarray,
    board_corners: np.ndarray,
    image_corners: np.ndarray,
    image_size: tuple[int, int],
    candidate: CandidateImagingModel,
) -> np.ndarray:
    homography = homography_from_points(board_corners, image_corners)
    warped = cv2.warpPerspective(
        board_texture,
        homography,
        image_size,
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0.5,
    )
    return encode_candidate_frame(warped, candidate)


def fullboard_residual_rms(
    observed_frame: np.ndarray,
    board_texture: np.ndarray,
    board_corners: np.ndarray,
    image_corners: np.ndarray,
    image_size: tuple[int, int],
    candidate: CandidateImagingModel,
    stride: int,
) -> float:
    predicted_linear = cv2.warpPerspective(
        board_texture,
        homography_from_points(board_corners, image_corners),
        image_size,
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0.5,
    )
    predicted_linear = apply_candidate_psf(predicted_linear, candidate)
    observed_linear = linearize_candidate_frame(observed_frame, candidate)
    mask = board_mask(board_corners, image_corners, image_size)
    stride = max(1, int(stride))
    residual = observed_linear[::stride, ::stride][mask[::stride, ::stride]] - predicted_linear[::stride, ::stride][
        mask[::stride, ::stride]
    ]
    if residual.size == 0:
        return float("inf")
    scale, offset = affine_match(predicted_linear[::stride, ::stride][mask[::stride, ::stride]], observed_linear[::stride, ::stride][mask[::stride, ::stride]])
    matched = scale * predicted_linear[::stride, ::stride][mask[::stride, ::stride]] + offset
    residual = observed_linear[::stride, ::stride][mask[::stride, ::stride]] - matched
    return float(np.sqrt(np.mean(residual * residual)))


def board_mask(board_corners: np.ndarray, image_corners: np.ndarray, image_size: tuple[int, int]) -> np.ndarray:
    del board_corners
    mask = np.zeros((int(image_size[1]), int(image_size[0])), dtype=np.uint8)
    cv2.fillConvexPoly(mask, np.round(image_corners).astype(np.int32), 1)
    return mask.astype(bool)


def fullboard_geometry_metrics(
    board_points: np.ndarray,
    board_corners: np.ndarray,
    truth_corners: np.ndarray,
    estimated_corners: np.ndarray,
) -> dict[str, float]:
    truth_h = homography_from_points(board_corners, truth_corners)
    estimated_h = homography_from_points(board_corners, estimated_corners)
    truth_points = warp_points(board_points, truth_h)
    estimated_points = warp_points(board_points, estimated_h)
    center_errors = np.linalg.norm(estimated_points - truth_points, axis=1)
    corner_errors = np.linalg.norm(estimated_corners - truth_corners, axis=1)
    return {
        "center_rms_px": float(np.sqrt(np.mean(center_errors * center_errors))),
        "center_p95_px": float(np.percentile(center_errors, 95)),
        "corner_rms_px": float(np.sqrt(np.mean(corner_errors * corner_errors))),
        "corner_p95_px": float(np.percentile(corner_errors, 95)),
    }


def fullboard_gates(metrics: dict[str, Any], max_grid_validation_image_rms_px: float) -> list[dict[str, Any]]:
    return [
        {
            "name": "fullboard_residual_improved",
            "accepted": safe_ratio_value(metrics.get("residual_improvement_ratio")) < 0.95,
            "value": metrics.get("residual_improvement_ratio"),
            "threshold": 0.95,
        },
        {
            "name": "fullboard_geometry_improved",
            "accepted": safe_ratio_value(metrics.get("center_improvement_ratio")) < 0.95,
            "value": metrics.get("center_improvement_ratio"),
            "threshold": 0.95,
        },
        {
            "name": "grid_consistency",
            "accepted": float(metrics.get("grid_validation_image_rms_px") or float("inf")) <= float(max_grid_validation_image_rms_px),
            "value": metrics.get("grid_validation_image_rms_px"),
            "threshold": float(max_grid_validation_image_rms_px),
        },
    ]


def truth_image_corners(config: PhaseFullBoardPhotometricConfig) -> np.ndarray:
    width, height = config.image_size
    margin_x = 0.22 * width
    margin_y = 0.17 * height
    return np.asarray(
        [
            [margin_x + 14.0, margin_y + 3.0],
            [width - margin_x - 7.0, margin_y + 18.0],
            [width - margin_x - 20.0, height - margin_y - 11.0],
            [margin_x + 8.0, height - margin_y - 22.0],
        ],
        dtype=np.float64,
    )


def board_control_points(config: PhaseFullBoardPhotometricConfig) -> np.ndarray:
    width, height = config.board_size_px
    xs = np.linspace(config.margin_px, width - config.margin_px, int(config.cols))
    ys = np.linspace(config.margin_px, height - config.margin_px, int(config.rows))
    points = np.asarray([[x, y] for y in ys for x in xs], dtype=np.float64)
    return points


def board_corner_points(board_size_px: tuple[int, int]) -> np.ndarray:
    width, height = board_size_px
    return np.asarray(
        [
            [0.0, 0.0],
            [float(width - 1), 0.0],
            [float(width - 1), float(height - 1)],
            [0.0, float(height - 1)],
        ],
        dtype=np.float64,
    )


def homography_from_points(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    homography, _ = cv2.findHomography(source.astype(np.float64), target.astype(np.float64), method=0)
    if homography is None:
        raise RuntimeError("failed to estimate fullboard homography")
    return homography


def warp_points(points: np.ndarray, homography: np.ndarray) -> np.ndarray:
    return cv2.perspectiveTransform(points.reshape(-1, 1, 2).astype(np.float64), homography).reshape(-1, 2)


def affine_match(source: np.ndarray, target: np.ndarray) -> tuple[float, float]:
    source_mean = float(np.mean(source))
    target_mean = float(np.mean(target))
    centered = source - source_mean
    denom = float(np.dot(centered, centered))
    if denom <= 1e-12:
        return 1.0, target_mean - source_mean
    scale = float(np.dot(centered, target - target_mean) / denom)
    return scale, target_mean - scale * source_mean


def candidate_by_name(candidates: tuple[CandidateImagingModel, ...], name: str | None) -> CandidateImagingModel | None:
    if name is None:
        return None
    for candidate in candidates:
        if candidate.name == name:
            return candidate
    return None


def safe_ratio(numerator: Any, denominator: Any) -> float | None:
    if numerator is None or denominator is None:
        return None
    denominator_float = float(denominator)
    if abs(denominator_float) <= 1e-12:
        return None
    return float(numerator) / denominator_float


def safe_ratio_value(value: Any) -> float:
    return float("inf") if value is None else float(value)


def points_tuple(points: np.ndarray) -> tuple[tuple[float, float], ...]:
    return tuple((float(point[0]), float(point[1])) for point in points.tolist())
