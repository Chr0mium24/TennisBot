from __future__ import annotations

from dataclasses import dataclass
import math

import cv2
import numpy as np

from camera_calib_lab.contracts.observations import Point2


def no_refinement(point: Point2) -> Point2:
    return point


@dataclass(frozen=True)
class FringePatchConfig:
    patch_size_px: int = 96
    pitch_px: float = 20.0
    phase_steps: int = 4
    envelope_scale: float = 0.55


@dataclass(frozen=True)
class CandidateImagingModel:
    name: str
    defocus_radius_px: float = 0.0
    defocus_ellipticity: float = 1.0
    defocus_angle_deg: float = 0.0
    motion_blur_px: float = 0.0
    motion_angle_deg: float = 0.0
    gamma: float = 1.0
    exposure: float = 1.0
    black_level: float = 0.0


@dataclass(frozen=True)
class PhotometricEstimate:
    center: tuple[float, float]
    candidate_name: str
    residual_rms: float
    direct_seed: tuple[float, float] | None

    def to_json_dict(self) -> dict[str, object]:
        return {
            "center": [float(self.center[0]), float(self.center[1])],
            "candidate_name": self.candidate_name,
            "residual_rms": float(self.residual_rms),
            "direct_seed": (
                None
                if self.direct_seed is None
                else [float(self.direct_seed[0]), float(self.direct_seed[1])]
            ),
        }


def render_fringe_xy_patch(
    center: np.ndarray,
    config: FringePatchConfig,
    pitch_px: float | None = None,
) -> list[np.ndarray]:
    y, x = np.mgrid[0 : config.patch_size_px, 0 : config.patch_size_px].astype(np.float64)
    pitch = float(config.pitch_px if pitch_px is None else pitch_px)
    omega = 2.0 * math.pi / pitch
    radius = np.hypot(x - float(center[0]), y - float(center[1]))
    envelope = np.exp(-0.5 * (radius / (float(config.envelope_scale) * config.patch_size_px)) ** 4)
    frames: list[np.ndarray] = []
    for axis in ("x", "y"):
        coord = x - float(center[0]) if axis == "x" else y - float(center[1])
        for step in range(int(config.phase_steps)):
            phase = 2.0 * math.pi * step / int(config.phase_steps)
            image = 0.52 + 0.36 * envelope * np.cos(omega * coord + phase)
            frames.append(np.clip(image, 0.0, 1.0).astype(np.float64))
    return frames


def encode_candidate_frames(
    frames: list[np.ndarray],
    model: CandidateImagingModel,
) -> list[np.ndarray]:
    return [encode_candidate_frame(frame, model) for frame in frames]


def encode_candidate_frame(frame: np.ndarray, model: CandidateImagingModel) -> np.ndarray:
    degraded = apply_candidate_psf(np.clip(frame, 0.0, 1.0).astype(np.float64), model)
    linear = np.clip(degraded * float(model.exposure) + float(model.black_level), 0.0, 1.0)
    encoded = np.power(linear, 1.0 / max(float(model.gamma), 1e-9))
    return np.clip(np.round(encoded * 255.0), 0, 255).astype(np.uint8)


def linearize_candidate_frame(frame: np.ndarray, model: CandidateImagingModel) -> np.ndarray:
    encoded = frame.astype(np.float64) / 255.0
    linear = np.power(np.clip(encoded, 0.0, 1.0), max(float(model.gamma), 1e-9))
    return np.clip((linear - float(model.black_level)) / max(float(model.exposure), 1e-9), 0.0, 1.0)


def apply_candidate_psf(frame: np.ndarray, model: CandidateImagingModel) -> np.ndarray:
    result = frame.copy()
    if model.defocus_radius_px > 0.05:
        kernel = defocus_kernel(
            radius_px=float(model.defocus_radius_px),
            ellipticity=float(model.defocus_ellipticity),
            angle_deg=float(model.defocus_angle_deg),
        )
        result = cv2.filter2D(result, -1, kernel, borderType=cv2.BORDER_REFLECT101)
    if model.motion_blur_px > 0.5:
        result = cv2.filter2D(
            result,
            -1,
            motion_kernel(float(model.motion_blur_px), float(model.motion_angle_deg)),
            borderType=cv2.BORDER_REFLECT101,
        )
    return result


def defocus_kernel(radius_px: float, ellipticity: float = 1.0, angle_deg: float = 0.0) -> np.ndarray:
    radius_x = max(0.25, float(radius_px))
    radius_y = max(0.25, radius_x * max(0.05, float(ellipticity)))
    half_size = max(1, int(math.ceil(max(radius_x, radius_y))))
    y, x = np.mgrid[-half_size : half_size + 1, -half_size : half_size + 1].astype(np.float64)
    theta = math.radians(float(angle_deg))
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)
    xr = cos_t * x + sin_t * y
    yr = -sin_t * x + cos_t * y
    mask = (xr / radius_x) ** 2 + (yr / radius_y) ** 2 <= 1.0
    kernel = mask.astype(np.float32)
    if float(np.sum(kernel)) <= 0.0:
        kernel[half_size, half_size] = 1.0
    return kernel / float(np.sum(kernel))


def motion_kernel(length_px: float, angle_deg: float = 0.0) -> np.ndarray:
    length = max(2, int(round(float(length_px))))
    size = max(3, length | 1)
    kernel = np.zeros((size, size), dtype=np.float32)
    center = size // 2
    half = 0.5 * (length - 1)
    theta = math.radians(float(angle_deg))
    dx = math.cos(theta)
    dy = math.sin(theta)
    for index in range(length):
        offset = index - half
        x = int(round(center + offset * dx))
        y = int(round(center + offset * dy))
        if 0 <= x < size and 0 <= y < size:
            kernel[y, x] += 1.0
    if float(np.sum(kernel)) <= 0.0:
        kernel[center, center] = 1.0
    return kernel / float(np.sum(kernel))


def estimate_fringe_xy_center(
    phase_frames: list[np.ndarray],
    initial_center: np.ndarray,
    pitch_px: float,
    phase_steps: int,
) -> np.ndarray | None:
    if len(phase_frames) != 2 * int(phase_steps) or phase_steps < 3:
        return None
    x_center = estimate_fringe_axis_center(phase_frames[:phase_steps], float(initial_center[0]), pitch_px, axis="x")
    y_center = estimate_fringe_axis_center(phase_frames[phase_steps:], float(initial_center[1]), pitch_px, axis="y")
    if x_center is None or y_center is None:
        return None
    center = np.asarray([x_center, y_center], dtype=np.float64)
    if np.linalg.norm(center - initial_center) > 0.35 * max(phase_frames[0].shape[:2]):
        return None
    return center


def estimate_fringe_axis_center(
    phase_frames: list[np.ndarray],
    initial_value: float,
    pitch_px: float,
    axis: str,
) -> float | None:
    frames = np.stack([frame.astype(np.float64) / 255.0 for frame in phase_frames], axis=0)
    phasor = phase_phasor(frames)
    amplitude = np.abs(phasor)
    valid = amplitude > np.percentile(amplitude, 45)
    if np.count_nonzero(valid) < 80:
        return None
    unit = phasor[valid] / np.maximum(amplitude[valid], 1e-9)
    y, x = np.mgrid[0 : frames.shape[1], 0 : frames.shape[2]].astype(np.float64)
    coord = x[valid] if axis == "x" else y[valid]
    weights = np.sqrt(amplitude[valid] / max(float(np.max(amplitude[valid])), 1e-9))
    omega = 2.0 * math.pi / float(pitch_px)
    coherence = np.sum(weights * unit * np.exp(-1j * omega * coord))
    if abs(complex(np.real(coherence), np.imag(coherence))) <= 1e-9:
        return None
    wrapped = (-float(np.angle(coherence)) / omega) % float(pitch_px)
    return unwrap_periodic_value(wrapped, initial_value, float(pitch_px))


def phase_phasor(frames: np.ndarray) -> np.ndarray:
    phases = np.asarray([2.0 * math.pi * index / frames.shape[0] for index in range(frames.shape[0])])
    return np.sum(frames * np.exp(-1j * phases)[:, None, None], axis=0)


def unwrap_periodic_value(wrapped: float, initial_value: float, pitch_px: float) -> float:
    period_shift = round((float(initial_value) - float(wrapped)) / float(pitch_px))
    return float(wrapped + period_shift * float(pitch_px))


def estimate_photometric_candidate_center(
    phase_frames: list[np.ndarray],
    initial_center: np.ndarray,
    config: FringePatchConfig,
    candidates: list[CandidateImagingModel],
) -> PhotometricEstimate | None:
    if not candidates:
        return None
    direct_seed = estimate_fringe_xy_center(phase_frames, initial_center, config.pitch_px, config.phase_steps)
    seed = np.asarray(initial_center if direct_seed is None else direct_seed, dtype=np.float64)
    best: tuple[float, np.ndarray, CandidateImagingModel] | None = None
    for candidate in candidates:
        observed = np.stack([linearize_candidate_frame(frame, candidate) for frame in phase_frames], axis=0)
        center, residual = refine_center_by_residual(seed, observed, config, candidate)
        if np.linalg.norm(center - initial_center) > 0.35 * config.patch_size_px:
            continue
        if best is None or residual < best[0]:
            best = (residual, center, candidate)
    if best is None:
        return None
    residual, center, candidate = best
    return PhotometricEstimate(
        center=(float(center[0]), float(center[1])),
        candidate_name=candidate.name,
        residual_rms=float(residual),
        direct_seed=None if direct_seed is None else (float(direct_seed[0]), float(direct_seed[1])),
    )


def refine_center_by_residual(
    seed: np.ndarray,
    observed: np.ndarray,
    config: FringePatchConfig,
    candidate: CandidateImagingModel,
) -> tuple[np.ndarray, float]:
    center = np.asarray(seed, dtype=np.float64).copy()
    best = photometric_residual_rms(center, observed, config, candidate)
    for step in (1.0, 0.25, 0.05, 0.01, 0.002, 0.0005):
        improved = True
        passes = 0
        while improved and passes < 12:
            improved = False
            passes += 1
            for dx in (-step, 0.0, step):
                for dy in (-step, 0.0, step):
                    if dx == 0.0 and dy == 0.0:
                        continue
                    trial = center + np.asarray([dx, dy], dtype=np.float64)
                    residual = photometric_residual_rms(trial, observed, config, candidate)
                    if residual + 1e-12 < best:
                        center = trial
                        best = residual
                        improved = True
    return center, best


def photometric_residual_rms(
    center: np.ndarray,
    observed: np.ndarray,
    config: FringePatchConfig,
    candidate: CandidateImagingModel,
) -> float:
    predicted = np.stack(
        [apply_candidate_psf(frame, candidate) for frame in render_fringe_xy_patch(center, config)],
        axis=0,
    )
    residuals = []
    for predicted_frame, observed_frame in zip(predicted, observed):
        scale, offset = affine_match(predicted_frame.reshape(-1), observed_frame.reshape(-1))
        matched = scale * predicted_frame + offset
        residuals.append((observed_frame - matched).reshape(-1))
    residual = np.concatenate(residuals)
    return float(np.sqrt(np.mean(residual * residual)))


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
