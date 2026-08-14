from __future__ import annotations

from dataclasses import dataclass
import math

import cv2
import numpy as np


@dataclass(frozen=True)
class PSFConfig:
    gaussian_sigma_px: float = 0.0
    gaussian_sigma_y_px: float | None = None
    gaussian_angle_deg: float = 0.0
    defocus_radius_px: float = 0.0
    defocus_ellipticity: float = 1.0
    defocus_angle_deg: float = 0.0
    central_obstruction: float = 0.0
    motion_blur_px: float = 0.0
    motion_angle_deg: float = 0.0


def apply_psf(image: np.ndarray, config: PSFConfig) -> np.ndarray:
    result = image.copy()
    if config.defocus_radius_px > 0.05:
        result = cv2.filter2D(result, -1, defocus_kernel(config), borderType=cv2.BORDER_REFLECT101)
    if config.gaussian_sigma_px > 0.0:
        kernel = anisotropic_gaussian_kernel(
            sigma_x=config.gaussian_sigma_px,
            sigma_y=config.gaussian_sigma_y_px or config.gaussian_sigma_px,
            angle_deg=config.gaussian_angle_deg,
        )
        result = cv2.filter2D(result, -1, kernel, borderType=cv2.BORDER_REFLECT101)
    if config.motion_blur_px > 1.0:
        result = cv2.filter2D(
            result,
            -1,
            motion_kernel(config.motion_blur_px, config.motion_angle_deg),
            borderType=cv2.BORDER_REFLECT101,
        )
    return np.clip(result, 0.0, 1.0).astype(np.float32)


def defocus_kernel(config: PSFConfig) -> np.ndarray:
    radius_x = max(0.25, float(config.defocus_radius_px))
    radius_y = max(0.25, radius_x * max(0.05, float(config.defocus_ellipticity)))
    half_size = max(1, int(math.ceil(max(radius_x, radius_y))))
    yy, xx = np.mgrid[-half_size : half_size + 1, -half_size : half_size + 1].astype(np.float64)
    xr, yr = rotate_coords(xx, yy, config.defocus_angle_deg)
    radius2 = (xr / radius_x) ** 2 + (yr / radius_y) ** 2
    mask = radius2 <= 1.0
    obstruction = float(np.clip(config.central_obstruction, 0.0, 0.95))
    if obstruction > 0.0:
        mask &= radius2 >= obstruction * obstruction
    kernel = mask.astype(np.float32)
    if float(np.sum(kernel)) <= 0.0:
        kernel[half_size, half_size] = 1.0
    return kernel / float(np.sum(kernel))


def anisotropic_gaussian_kernel(sigma_x: float, sigma_y: float, angle_deg: float) -> np.ndarray:
    sigma_x = max(float(sigma_x), 1e-3)
    sigma_y = max(float(sigma_y), 1e-3)
    half_size = max(1, int(math.ceil(4.0 * max(sigma_x, sigma_y))))
    yy, xx = np.mgrid[-half_size : half_size + 1, -half_size : half_size + 1].astype(np.float64)
    xr, yr = rotate_coords(xx, yy, angle_deg)
    kernel = np.exp(-0.5 * ((xr / sigma_x) ** 2 + (yr / sigma_y) ** 2)).astype(np.float32)
    return kernel / float(np.sum(kernel))


def motion_kernel(length_px: float, angle_deg: float) -> np.ndarray:
    length = max(float(length_px), 1.0)
    half_size = max(1, int(math.ceil(length / 2.0 + 1.0)))
    yy, xx = np.mgrid[-half_size : half_size + 1, -half_size : half_size + 1].astype(np.float64)
    xr, yr = rotate_coords(xx, yy, angle_deg)
    mask = (np.abs(yr) <= 0.5) & (np.abs(xr) <= 0.5 * length)
    kernel = mask.astype(np.float32)
    if float(np.sum(kernel)) <= 0.0:
        kernel[half_size, half_size] = 1.0
    return kernel / float(np.sum(kernel))


def rotate_coords(x: np.ndarray, y: np.ndarray, angle_deg: float) -> tuple[np.ndarray, np.ndarray]:
    theta = math.radians(float(angle_deg))
    c = math.cos(theta)
    s = math.sin(theta)
    return c * x + s * y, -s * x + c * y
