from __future__ import annotations

from dataclasses import dataclass
import math

import cv2
import numpy as np


@dataclass(frozen=True)
class PhaseRunConfig:
    patch_size_px: int
    repeats: int
    disk_radius_px: float
    ring_pitch_px: float
    lowfreq_multiplier: float
    edge_width_px: float
    center_jitter_px: float
    phase_steps: int
    seed: int


@dataclass(frozen=True)
class PhaseCondition:
    defocus_radius_px: float
    gaussian_sigma_px: float
    read_noise_e: float
    full_well_e: float
    bit_depth: int
    gamma: float
    black_level: float
    exposure: float
    shot_noise: bool


def render_disk(run_config: PhaseRunConfig, center: np.ndarray) -> np.ndarray:
    xx, yy = pixel_grid(run_config.patch_size_px)
    radius = np.hypot(xx - center[0], yy - center[1])
    edge = 1.0 / (1.0 + np.exp((radius - run_config.disk_radius_px) / max(run_config.edge_width_px, 1e-6)))
    image = 0.92 - 0.78 * edge
    return np.clip(image.astype(np.float32), 0.0, 1.0)


def render_phase_circular_grating(
    run_config: PhaseRunConfig,
    center: np.ndarray,
    pitch_px: float | None = None,
) -> list[np.ndarray]:
    xx, yy = pixel_grid(run_config.patch_size_px)
    radius = np.hypot(xx - center[0], yy - center[1])
    omega = 2.0 * math.pi / (run_config.ring_pitch_px if pitch_px is None else pitch_px)
    envelope = np.exp(-0.5 * (radius / (0.47 * run_config.patch_size_px)) ** 4)
    frames = []
    for step in range(run_config.phase_steps):
        phase = 2.0 * math.pi * step / run_config.phase_steps
        image = 0.52 + 0.36 * envelope * np.cos(omega * radius + phase)
        frames.append(np.clip(image.astype(np.float32), 0.0, 1.0))
    return frames


def render_phase_fringe_xy(
    run_config: PhaseRunConfig,
    center: np.ndarray,
    pitch_px: float | None = None,
) -> list[np.ndarray]:
    xx, yy = pixel_grid(run_config.patch_size_px)
    omega = 2.0 * math.pi / (run_config.ring_pitch_px if pitch_px is None else pitch_px)
    radius = np.hypot(xx - center[0], yy - center[1])
    envelope = np.exp(-0.5 * (radius / (0.55 * run_config.patch_size_px)) ** 4)
    frames = []
    for axis in ["x", "y"]:
        coord = xx - center[0] if axis == "x" else yy - center[1]
        for step in range(run_config.phase_steps):
            phase = 2.0 * math.pi * step / run_config.phase_steps
            image = 0.52 + 0.36 * envelope * np.cos(omega * coord + phase)
            frames.append(np.clip(image.astype(np.float32), 0.0, 1.0))
    return frames


def pixel_grid(size: int) -> tuple[np.ndarray, np.ndarray]:
    y, x = np.mgrid[0:size, 0:size].astype(np.float64)
    return x, y


def apply_defocus(image: np.ndarray, radius_px: float) -> np.ndarray:
    if radius_px <= 0.05:
        return image.copy()
    kernel = defocus_kernel(radius_px)
    return cv2.filter2D(image, -1, kernel, borderType=cv2.BORDER_REFLECT101)


def defocus_kernel(radius_px: float) -> np.ndarray:
    radius_i = max(1, int(math.ceil(radius_px)))
    yy, xx = np.mgrid[-radius_i : radius_i + 1, -radius_i : radius_i + 1].astype(np.float64)
    mask = (xx * xx + yy * yy) <= radius_px * radius_px
    kernel = mask.astype(np.float32)
    if float(np.sum(kernel)) <= 0.0:
        kernel[radius_i, radius_i] = 1.0
    return kernel / float(np.sum(kernel))
