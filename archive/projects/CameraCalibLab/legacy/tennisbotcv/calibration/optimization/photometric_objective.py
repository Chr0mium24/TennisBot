from __future__ import annotations

import cv2
import numpy as np
from scipy.optimize import least_squares

from tennisbotcv.calibration.detection import phase_decode
from tennisbotcv.calibration.targets import phase_render


def estimate_multifrequency_fringe_photometric_center(
    highfreq_frames: list[np.ndarray],
    lowfreq_frames: list[np.ndarray],
    initial_center: np.ndarray,
    high_pitch_px: float,
    low_pitch_px: float,
    phase_steps: int,
    run_config: phase_render.PhaseRunConfig,
    condition: phase_render.PhaseCondition,
) -> np.ndarray | None:
    seed = phase_decode.estimate_multifrequency_fringe_xy_center(
        highfreq_frames=highfreq_frames,
        lowfreq_frames=lowfreq_frames,
        initial_center=initial_center,
        high_pitch_px=high_pitch_px,
        low_pitch_px=low_pitch_px,
        phase_steps=phase_steps,
    )
    if seed is None:
        seed = phase_decode.estimate_fringe_xy_center(
            phase_frames=lowfreq_frames,
            initial_center=initial_center,
            pitch_px=low_pitch_px,
            phase_steps=phase_steps,
        )
    if seed is None:
        return None
    return estimate_fringe_photometric_center(
        phase_frames=highfreq_frames,
        initial_center=initial_center,
        run_config=run_config,
        condition=condition,
        seed_center=seed,
    )


def estimate_phase_photometric_center(
    phase_frames: list[np.ndarray],
    initial_center: np.ndarray,
    run_config: phase_render.PhaseRunConfig,
    condition: phase_render.PhaseCondition,
) -> np.ndarray | None:
    if len(phase_frames) != run_config.phase_steps:
        return None
    observed = np.stack([linearize_observed_frame(frame, condition) for frame in phase_frames], axis=0)
    observed = observed[:, ::2, ::2]
    seed = photometric_center_seed(observed, initial_center, run_config, condition)
    if seed is None:
        return None

    def residual(params: np.ndarray) -> np.ndarray:
        predicted = predict_phase_observation(params[:2], run_config, condition)[:, ::2, ::2]
        values = []
        for obs_frame, pred_frame in zip(observed, predicted):
            fit = affine_match(pred_frame.reshape(-1), obs_frame.reshape(-1))
            matched = fit[0] * pred_frame + fit[1]
            values.append((obs_frame - matched).reshape(-1))
        return np.concatenate(values)

    result = least_squares(
        residual,
        seed,
        method="trf",
        max_nfev=160,
        x_scale=np.asarray([2.0, 2.0]),
        ftol=1e-11,
        xtol=1e-11,
        gtol=1e-11,
    )
    if not result.success:
        return None
    center = result.x[:2]
    if np.linalg.norm(center - initial_center) > 0.35 * run_config.patch_size_px:
        return None
    return center.astype(np.float64)


def estimate_fringe_photometric_center(
    phase_frames: list[np.ndarray],
    initial_center: np.ndarray,
    run_config: phase_render.PhaseRunConfig,
    condition: phase_render.PhaseCondition,
    seed_center: np.ndarray | None = None,
) -> np.ndarray | None:
    if len(phase_frames) != 2 * run_config.phase_steps:
        return None
    if seed_center is None:
        direct_seed = phase_decode.estimate_fringe_xy_center(
            phase_frames=phase_frames,
            initial_center=initial_center,
            pitch_px=run_config.ring_pitch_px,
            phase_steps=run_config.phase_steps,
        )
        seed = initial_center if direct_seed is None else direct_seed
    else:
        seed = seed_center
    observed = np.stack([linearize_observed_frame(frame, condition) for frame in phase_frames], axis=0)
    observed = observed[:, ::2, ::2]

    def residual(params: np.ndarray) -> np.ndarray:
        predicted = predict_fringe_observation(params[:2], run_config, condition)[:, ::2, ::2]
        values = []
        for obs_frame, pred_frame in zip(observed, predicted):
            fit = affine_match(pred_frame.reshape(-1), obs_frame.reshape(-1))
            matched = fit[0] * pred_frame + fit[1]
            values.append((obs_frame - matched).reshape(-1))
        return np.concatenate(values)

    result = least_squares(
        residual,
        seed,
        method="trf",
        max_nfev=160,
        x_scale=np.asarray([2.0, 2.0]),
        ftol=1e-11,
        xtol=1e-11,
        gtol=1e-11,
    )
    if not result.success:
        return None
    center = result.x[:2]
    if np.linalg.norm(center - initial_center) > 0.35 * run_config.patch_size_px:
        return None
    return center.astype(np.float64)


def photometric_center_seed(
    observed: np.ndarray,
    initial_center: np.ndarray,
    run_config: phase_render.PhaseRunConfig,
    condition: phase_render.PhaseCondition,
) -> np.ndarray | None:
    best_cost = float("inf")
    best_center: np.ndarray | None = None
    for dx in np.linspace(-6.0, 6.0, 7):
        for dy in np.linspace(-6.0, 6.0, 7):
            center = np.asarray([initial_center[0] + dx, initial_center[1] + dy], dtype=np.float64)
            predicted = predict_phase_observation(center, run_config, condition)[:, ::2, ::2]
            cost = 0.0
            for obs_frame, pred_frame in zip(observed, predicted):
                fit = affine_match(pred_frame.reshape(-1), obs_frame.reshape(-1))
                residual = obs_frame - (fit[0] * pred_frame + fit[1])
                cost += float(np.mean(residual * residual))
            if cost < best_cost:
                best_cost = cost
                best_center = center
    return best_center


def predict_phase_observation(
    center: np.ndarray,
    run_config: phase_render.PhaseRunConfig,
    condition: phase_render.PhaseCondition,
) -> np.ndarray:
    frames = []
    for linear in phase_render.render_phase_circular_grating(run_config, center):
        blurred = phase_render.apply_defocus(linear, condition.defocus_radius_px)
        if condition.gaussian_sigma_px > 0:
            blurred = cv2.GaussianBlur(blurred, (0, 0), condition.gaussian_sigma_px)
        frames.append(np.clip(blurred, 0.0, 1.0))
    return np.stack(frames, axis=0).astype(np.float64)


def predict_fringe_observation(
    center: np.ndarray,
    run_config: phase_render.PhaseRunConfig,
    condition: phase_render.PhaseCondition,
) -> np.ndarray:
    frames = []
    for linear in phase_render.render_phase_fringe_xy(run_config, center):
        blurred = phase_render.apply_defocus(linear, condition.defocus_radius_px)
        if condition.gaussian_sigma_px > 0:
            blurred = cv2.GaussianBlur(blurred, (0, 0), condition.gaussian_sigma_px)
        frames.append(np.clip(blurred, 0.0, 1.0))
    return np.stack(frames, axis=0).astype(np.float64)


def linearize_observed_frame(gray: np.ndarray, condition: phase_render.PhaseCondition) -> np.ndarray:
    encoded = gray.astype(np.float64) / 255.0
    linear_noisy = np.power(np.clip(encoded, 0.0, 1.0), condition.gamma)
    return np.clip((linear_noisy - condition.black_level) / max(condition.exposure, 1e-9), 0.0, 1.0)


def affine_match(predicted: np.ndarray, observed: np.ndarray) -> tuple[float, float]:
    pred_mean = float(np.mean(predicted))
    obs_mean = float(np.mean(observed))
    pred_centered = predicted - pred_mean
    obs_centered = observed - obs_mean
    denominator = float(np.dot(pred_centered, pred_centered))
    if denominator <= 1e-12:
        return 1.0, obs_mean - pred_mean
    alpha = float(np.dot(pred_centered, obs_centered) / denominator)
    beta = obs_mean - alpha * pred_mean
    return alpha, beta
