from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class FullBoardRunConfig:
    width: int
    height: int
    cols: int
    rows: int
    board_spacing_px: float
    board_margin_px: float
    active_pattern: str
    ring_pitch_px: float
    lowfreq_multiplier: float
    phase_steps: int
    coarse_noise_px: float
    seed: int
    residual_stride: int
    residual_mode: str
    phase_residual_weight: float
    optimization_scales: tuple[float, ...]
    fit_defocus_candidates_px: tuple[float, ...]
    fit_imaging_candidates: tuple[str, ...]
    observed_imaging_scenario: str
    grid_validation_patch_px: int
    grid_validation_max_image_rms_px: float


def render_board_phase_texture(
    run_config: FullBoardRunConfig,
) -> tuple[list[np.ndarray], np.ndarray, np.ndarray]:
    board_w = 2.0 * run_config.board_margin_px + (run_config.cols - 1) * run_config.board_spacing_px
    board_h = 2.0 * run_config.board_margin_px + (run_config.rows - 1) * run_config.board_spacing_px
    width = int(round(board_w))
    height = int(round(board_h))
    centers = []
    for row in range(run_config.rows):
        for col in range(run_config.cols):
            centers.append(
                [
                    run_config.board_margin_px + col * run_config.board_spacing_px,
                    run_config.board_margin_px + row * run_config.board_spacing_px,
                ]
            )
    center_array = np.asarray(centers, dtype=np.float64)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)
    dx_stack = xx[None, :, :] - center_array[:, 0, None, None]
    dy_stack = yy[None, :, :] - center_array[:, 1, None, None]
    radii = np.hypot(dx_stack, dy_stack)
    nearest_index = np.argmin(radii, axis=0)
    nearest = np.take_along_axis(radii, nearest_index[None, :, :], axis=0)[0]
    nearest_dx = np.take_along_axis(dx_stack, nearest_index[None, :, :], axis=0)[0]
    nearest_dy = np.take_along_axis(dy_stack, nearest_index[None, :, :], axis=0)[0]
    envelope = np.exp(-0.5 * (nearest / (0.48 * run_config.board_spacing_px)) ** 4)
    omega = 2.0 * math.pi / run_config.ring_pitch_px
    frames = []
    if run_config.active_pattern == "circular":
        for step in range(run_config.phase_steps):
            phase = 2.0 * math.pi * step / run_config.phase_steps
            frame = 0.52 + 0.36 * envelope * np.cos(omega * nearest + phase)
            frames.append(np.clip(frame.astype(np.float32), 0.0, 1.0))
    elif run_config.active_pattern in {"fringe_xy", "fringe_xy_multifrequency"}:
        frequency_pitches = [run_config.ring_pitch_px]
        if run_config.active_pattern == "fringe_xy_multifrequency":
            frequency_pitches = [run_config.ring_pitch_px * run_config.lowfreq_multiplier, run_config.ring_pitch_px]
        for pitch in frequency_pitches:
            axis_omega = 2.0 * math.pi / pitch
            for axis_values in [nearest_dx, nearest_dy]:
                for step in range(run_config.phase_steps):
                    phase = 2.0 * math.pi * step / run_config.phase_steps
                    frame = 0.52 + 0.36 * envelope * np.cos(axis_omega * axis_values + phase)
                    frames.append(np.clip(frame.astype(np.float32), 0.0, 1.0))
    else:
        raise ValueError(run_config.active_pattern)
    corners = np.asarray(
        [
            [0.0, 0.0],
            [board_w - 1.0, 0.0],
            [board_w - 1.0, board_h - 1.0],
            [0.0, board_h - 1.0],
        ],
        dtype=np.float64,
    )
    return frames, center_array, corners
