from __future__ import annotations

import numpy as np

from tennisbotcv.calibration.imaging import (
    apply_screen_refraction_surrogate,
    make_observed_imaging_config,
)
from tennisbotcv.calibration.targets.phase_render import PhaseCondition


def test_screen_refraction_scenario_uses_subpixel_nonhomographic_warp() -> None:
    condition = PhaseCondition(
        defocus_radius_px=5.0,
        gaussian_sigma_px=0.2,
        read_noise_e=0.2,
        full_well_e=9000.0,
        bit_depth=10,
        gamma=2.2,
        black_level=0.0,
        exposure=0.9,
        shot_noise=False,
    )

    weak = make_observed_imaging_config("screen_refraction_weak", condition)
    strong = make_observed_imaging_config("screen_refraction_strong", condition)

    assert weak.screen_refraction_px > 0.0
    assert strong.screen_refraction_px > weak.screen_refraction_px

    image = np.zeros((64, 96), dtype=np.float32)
    image[16:48, 24:72] = 1.0
    corners = np.asarray([[20.0, 14.0], [76.0, 12.0], [78.0, 50.0], [18.0, 52.0]], dtype=np.float64)

    weak_warped = apply_screen_refraction_surrogate(image, corners, weak.screen_refraction_px)
    strong_warped = apply_screen_refraction_surrogate(image, corners, strong.screen_refraction_px)

    weak_delta = float(np.mean(np.abs(weak_warped - image)))
    strong_delta = float(np.mean(np.abs(strong_warped - image)))
    assert weak_delta > 0.0
    assert strong_delta > weak_delta
