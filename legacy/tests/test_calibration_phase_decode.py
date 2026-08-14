from __future__ import annotations

import numpy as np

from tennisbotcv.calibration.detection.phase_decode import estimate_phase_center, unwrap_periodic_value
from tennisbotcv.calibration.targets.phase_render import PhaseRunConfig, render_phase_circular_grating


def test_circular_phase_decode_recovers_subpixel_center() -> None:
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
    truth = np.asarray([47.4, 51.8], dtype=np.float64)
    frames = [np.round(frame * 255.0).astype(np.uint8) for frame in render_phase_circular_grating(config, truth)]

    estimate = estimate_phase_center(
        phase_frames=frames,
        initial_center=np.asarray([48.0, 48.0], dtype=np.float64),
        pitch_px=20.0,
    )

    assert estimate is not None
    assert np.linalg.norm(estimate - truth) < 0.05


def test_unwrap_periodic_value_selects_period_nearest_initial_value() -> None:
    assert unwrap_periodic_value(wrapped=1.5, initial_value=41.0, pitch_px=20.0) == 41.5
