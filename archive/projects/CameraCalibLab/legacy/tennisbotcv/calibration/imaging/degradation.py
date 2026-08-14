from __future__ import annotations

import numpy as np

from tennisbotcv.calibration.imaging.isp import ISPConfig, apply_isp_to_gray
from tennisbotcv.calibration.imaging.psf import PSFConfig, apply_psf


def apply_imaging_chain_to_gray(
    linear: np.ndarray,
    psf: PSFConfig,
    isp: ISPConfig,
    rng: np.random.Generator,
) -> np.ndarray:
    optical = apply_psf(np.clip(linear, 0.0, 1.0).astype(np.float32), psf)
    return apply_isp_to_gray(optical, isp, rng)
