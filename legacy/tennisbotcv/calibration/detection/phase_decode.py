from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import least_squares


def estimate_phase_center(
    phase_frames: list[np.ndarray],
    initial_center: np.ndarray,
    pitch_px: float,
) -> np.ndarray | None:
    if len(phase_frames) < 3:
        return None
    frames = np.stack([frame.astype(np.float64) / 255.0 for frame in phase_frames], axis=0)
    phasor = phase_phasor(frames)
    amplitude = np.abs(phasor)
    valid = amplitude > np.percentile(amplitude, 45)
    if np.count_nonzero(valid) < 80:
        return None
    unit = phasor[valid] / np.maximum(amplitude[valid], 1e-9)
    yy, xx = np.mgrid[0 : frames.shape[1], 0 : frames.shape[2]].astype(np.float64)
    x = xx[valid]
    y = yy[valid]
    weights = np.sqrt(amplitude[valid] / max(float(np.max(amplitude[valid])), 1e-9))
    omega = 2.0 * math.pi / pitch_px
    seed = phase_center_seed(x, y, unit, weights, initial_center, omega)
    if seed is None:
        return None

    def residual(params: np.ndarray) -> np.ndarray:
        cx, cy, phi0 = params
        radius = np.hypot(x - cx, y - cy)
        predicted = np.exp(1j * (omega * radius + phi0))
        diff = (unit - predicted) * weights
        return np.concatenate([diff.real, diff.imag])

    result = least_squares(
        residual,
        seed,
        method="trf",
        max_nfev=80,
        x_scale=np.asarray([2.0, 2.0, 1.0]),
        ftol=1e-10,
        xtol=1e-10,
        gtol=1e-10,
    )
    if not result.success:
        return None
    center = result.x[:2]
    if np.linalg.norm(center - initial_center) > 0.35 * max(frames.shape[1], frames.shape[2]):
        return None
    return center.astype(np.float64)


def estimate_multifrequency_concentric_center(
    highfreq_frames: list[np.ndarray],
    lowfreq_frames: list[np.ndarray],
    initial_center: np.ndarray,
    high_pitch_px: float,
    low_pitch_px: float,
) -> np.ndarray | None:
    low_estimate = estimate_phase_center(lowfreq_frames, initial_center, low_pitch_px)
    if low_estimate is None:
        return None
    return estimate_phase_center(highfreq_frames, low_estimate, high_pitch_px)


def estimate_fringe_xy_center(
    phase_frames: list[np.ndarray],
    initial_center: np.ndarray,
    pitch_px: float,
    phase_steps: int,
) -> np.ndarray | None:
    if len(phase_frames) != 2 * phase_steps or phase_steps < 3:
        return None
    x_center = estimate_fringe_axis_center(
        phase_frames=phase_frames[:phase_steps],
        initial_value=float(initial_center[0]),
        pitch_px=pitch_px,
        axis="x",
    )
    y_center = estimate_fringe_axis_center(
        phase_frames=phase_frames[phase_steps:],
        initial_value=float(initial_center[1]),
        pitch_px=pitch_px,
        axis="y",
    )
    if x_center is None or y_center is None:
        return None
    center = np.asarray([x_center, y_center], dtype=np.float64)
    if np.linalg.norm(center - initial_center) > 0.35 * phase_frames[0].shape[0]:
        return None
    return center


def estimate_multifrequency_fringe_xy_center(
    highfreq_frames: list[np.ndarray],
    lowfreq_frames: list[np.ndarray],
    initial_center: np.ndarray,
    high_pitch_px: float,
    low_pitch_px: float,
    phase_steps: int,
) -> np.ndarray | None:
    low_estimate = estimate_fringe_xy_center(
        phase_frames=lowfreq_frames,
        initial_center=initial_center,
        pitch_px=low_pitch_px,
        phase_steps=phase_steps,
    )
    if low_estimate is None:
        return None
    return estimate_fringe_xy_center(
        phase_frames=highfreq_frames,
        initial_center=low_estimate,
        pitch_px=high_pitch_px,
        phase_steps=phase_steps,
    )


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
    yy, xx = np.mgrid[0 : frames.shape[1], 0 : frames.shape[2]].astype(np.float64)
    coord = xx[valid] if axis == "x" else yy[valid]
    weights = np.sqrt(amplitude[valid] / max(float(np.max(amplitude[valid])), 1e-9))
    omega = 2.0 * math.pi / pitch_px
    coherence = np.sum(weights * unit * np.exp(-1j * omega * coord))
    if abs(compute_complex_scalar(coherence)) <= 1e-9:
        return None
    wrapped = (-float(np.angle(coherence)) / omega) % pitch_px
    return unwrap_periodic_value(wrapped, initial_value, pitch_px)


def phase_phasor(frames: np.ndarray) -> np.ndarray:
    phases = np.asarray([2.0 * math.pi * index / frames.shape[0] for index in range(frames.shape[0])])
    return np.sum(frames * np.exp(-1j * phases)[:, None, None], axis=0)


def unwrap_periodic_value(wrapped: float, initial_value: float, pitch_px: float) -> float:
    period_shift = round((initial_value - wrapped) / pitch_px)
    return float(wrapped + period_shift * pitch_px)


def phase_center_seed(
    x: np.ndarray,
    y: np.ndarray,
    unit: np.ndarray,
    weights: np.ndarray,
    initial_center: np.ndarray,
    omega: float,
) -> np.ndarray | None:
    best_score = -1.0
    best_params: np.ndarray | None = None
    offsets = np.linspace(-6.0, 6.0, 7)
    for dx in offsets:
        for dy in offsets:
            cx = initial_center[0] + dx
            cy = initial_center[1] + dy
            radius = np.hypot(x - cx, y - cy)
            base = np.exp(1j * omega * radius)
            coherence = np.sum(weights * unit * np.conj(base))
            score = abs(compute_complex_scalar(coherence))
            if score > best_score:
                best_score = score
                phi0 = float(np.angle(coherence))
                best_params = np.asarray([cx, cy, phi0], dtype=np.float64)
    return best_params


def compute_complex_scalar(value: complex | np.complexfloating[Any]) -> complex:
    return complex(np.real(value), np.imag(value))
