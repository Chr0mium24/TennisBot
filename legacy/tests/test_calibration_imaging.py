from __future__ import annotations

import numpy as np

from tennisbotcv.calibration.imaging import (
    ISPConfig,
    PSFConfig,
    apply_imaging_chain_to_gray,
    apply_psf,
    linearize_gray,
    motion_kernel,
)
from tennisbotcv.calibration.imaging.psf import defocus_kernel


def test_psf_kernels_are_normalized() -> None:
    defocus = defocus_kernel(PSFConfig(defocus_radius_px=3.0, defocus_ellipticity=0.7))
    motion = motion_kernel(length_px=5.0, angle_deg=22.0)

    assert np.isclose(np.sum(defocus), 1.0)
    assert np.isclose(np.sum(motion), 1.0)
    assert defocus.ndim == 2
    assert motion.ndim == 2


def test_apply_psf_preserves_float_image_shape_and_range() -> None:
    image = np.zeros((32, 48), dtype=np.float32)
    image[16, 24] = 1.0

    blurred = apply_psf(
        image,
        PSFConfig(defocus_radius_px=2.0, gaussian_sigma_px=0.4, motion_blur_px=3.0),
    )

    assert blurred.shape == image.shape
    assert blurred.dtype == np.float32
    assert 0.0 <= float(np.min(blurred)) <= float(np.max(blurred)) <= 1.0


def test_imaging_chain_and_linearization_round_trip_shape() -> None:
    rng = np.random.default_rng(20260610)
    linear = np.linspace(0.05, 0.95, 64 * 48, dtype=np.float32).reshape(48, 64)
    isp = ISPConfig(
        read_noise_e=0.0,
        shot_noise=False,
        bit_depth=10,
        gamma=2.2,
        exposure=0.9,
        bayer=False,
    )

    gray = apply_imaging_chain_to_gray(
        linear,
        PSFConfig(defocus_radius_px=0.0, gaussian_sigma_px=0.0),
        isp,
        rng,
    )
    recovered = linearize_gray(gray, isp)

    assert gray.shape == linear.shape
    assert gray.dtype == np.uint8
    assert recovered.shape == linear.shape
    assert recovered.dtype == np.float64
    assert float(np.mean(recovered)) > 0.0
