from __future__ import annotations

import numpy as np

from tennisbotcv.calibration.detection import estimate_fringe_xy_center, estimate_multifrequency_fringe_xy_center
from tennisbotcv.calibration.targets.phase_render import PhaseCondition, PhaseRunConfig, render_phase_fringe_xy
from tennisbotcv.calibration.optimization import estimate_multifrequency_fringe_photometric_center


def test_multifrequency_fringe_xy_uses_low_frequency_unwrap() -> None:
    config = PhaseRunConfig(
        patch_size_px=96,
        repeats=0,
        disk_radius_px=15.0,
        ring_pitch_px=20.0,
        lowfreq_multiplier=2.0,
        edge_width_px=0.8,
        center_jitter_px=0.0,
        phase_steps=4,
        seed=20260610,
    )
    truth = np.asarray([66.2, 29.4], dtype=np.float64)
    initial = np.asarray([48.0, 48.0], dtype=np.float64)
    high_frames = [np.round(frame * 255.0).astype(np.uint8) for frame in render_phase_fringe_xy(config, truth)]
    low_frames = [
        np.round(frame * 255.0).astype(np.uint8)
        for frame in render_phase_fringe_xy(config, truth, pitch_px=40.0)
    ]

    high_only = estimate_fringe_xy_center(
        phase_frames=high_frames,
        initial_center=initial,
        pitch_px=20.0,
        phase_steps=4,
    )
    multifrequency = estimate_multifrequency_fringe_xy_center(
        highfreq_frames=high_frames,
        lowfreq_frames=low_frames,
        initial_center=initial,
        high_pitch_px=20.0,
        low_pitch_px=40.0,
        phase_steps=4,
    )

    assert high_only is not None
    assert multifrequency is not None
    assert np.linalg.norm(high_only - truth) > 10.0
    assert np.linalg.norm(multifrequency - truth) < 0.05


def test_multifrequency_fringe_photometric_uses_unwrapped_seed() -> None:
    config = PhaseRunConfig(
        patch_size_px=96,
        repeats=0,
        disk_radius_px=15.0,
        ring_pitch_px=20.0,
        lowfreq_multiplier=4.0,
        edge_width_px=0.8,
        center_jitter_px=0.0,
        phase_steps=4,
        seed=20260610,
    )
    condition = PhaseCondition(
        defocus_radius_px=0.0,
        gaussian_sigma_px=0.0,
        read_noise_e=0.0,
        full_well_e=9000.0,
        bit_depth=10,
        gamma=1.0,
        black_level=0.0,
        exposure=1.0,
        shot_noise=False,
    )
    truth = np.asarray([66.2, 29.4], dtype=np.float64)
    initial = np.asarray([48.0, 48.0], dtype=np.float64)
    high_frames = [np.round(frame * 255.0).astype(np.uint8) for frame in render_phase_fringe_xy(config, truth)]
    low_frames = [
        np.round(frame * 255.0).astype(np.uint8)
        for frame in render_phase_fringe_xy(config, truth, pitch_px=80.0)
    ]

    estimate = estimate_multifrequency_fringe_photometric_center(
        highfreq_frames=high_frames,
        lowfreq_frames=low_frames,
        initial_center=initial,
        high_pitch_px=20.0,
        low_pitch_px=80.0,
        phase_steps=4,
        run_config=config,
        condition=condition,
    )

    assert estimate is not None
    assert np.linalg.norm(estimate - truth) < 0.05
