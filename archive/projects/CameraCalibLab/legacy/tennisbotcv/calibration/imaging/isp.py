from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class ISPConfig:
    read_noise_e: float = 2.0
    row_noise_e: float = 0.0
    dsnu_e: float = 0.0
    prnu_sigma: float = 0.0
    full_well_e: float = 9000.0
    shot_noise: bool = True
    bit_depth: int = 10
    gamma: float = 2.2
    exposure: float = 0.9
    black_level: float = 0.0
    vignetting: float = 0.0
    denoise_sigma_px: float = 0.0
    sharpen_amount: float = 0.0
    sharpen_sigma_px: float = 1.0
    bayer: bool = True
    demosaic: str = "bilinear"
    jpeg_quality: int = 0


def apply_isp_to_gray(image: np.ndarray, config: ISPConfig, rng: np.random.Generator) -> np.ndarray:
    linear = np.clip(image, 0.0, 1.0).astype(np.float32)
    if config.vignetting > 0.0:
        linear = apply_vignetting(linear, config.vignetting)
    signal_e = np.clip(linear * config.exposure, 0.0, 1.0) * float(config.full_well_e)
    if config.prnu_sigma > 0.0:
        signal_e = signal_e * np.clip(1.0 + rng.normal(0.0, config.prnu_sigma, size=signal_e.shape), 0.2, 2.0)
    if config.shot_noise:
        signal_e = rng.poisson(np.clip(signal_e, 0.0, config.full_well_e)).astype(np.float32)
    if config.dsnu_e > 0.0:
        signal_e = signal_e + rng.normal(0.0, config.dsnu_e, size=signal_e.shape).astype(np.float32)
    if config.row_noise_e > 0.0:
        row_noise = rng.normal(0.0, config.row_noise_e, size=(signal_e.shape[0], 1)).astype(np.float32)
        signal_e = signal_e + row_noise
    if config.read_noise_e > 0.0:
        signal_e = signal_e + rng.normal(0.0, config.read_noise_e, size=signal_e.shape).astype(np.float32)
    linear_noisy = np.clip(signal_e / max(float(config.full_well_e), 1e-9) + config.black_level, 0.0, 1.0)
    if config.denoise_sigma_px > 0.0:
        linear_noisy = cv2.GaussianBlur(linear_noisy, (0, 0), config.denoise_sigma_px)
    levels = float((1 << int(config.bit_depth)) - 1)
    quantized = np.round(np.clip(linear_noisy, 0.0, 1.0) * levels) / levels
    encoded = np.power(np.clip(quantized, 0.0, 1.0), 1.0 / max(float(config.gamma), 1e-6))
    mono8 = np.clip(np.round(encoded * 255.0), 0, 255).astype(np.uint8)
    if config.bayer:
        gray = demosaic_gray(mono8, config.demosaic)
    else:
        gray = mono8
    if config.sharpen_amount > 0.0:
        gray = unsharp_mask(gray, config.sharpen_amount, config.sharpen_sigma_px)
    if config.jpeg_quality > 0:
        ok, encoded_jpeg = cv2.imencode(".jpg", gray, [int(cv2.IMWRITE_JPEG_QUALITY), int(config.jpeg_quality)])
        if ok:
            gray = cv2.imdecode(encoded_jpeg, cv2.IMREAD_GRAYSCALE)
    return gray


def apply_vignetting(image: np.ndarray, strength: float) -> np.ndarray:
    height, width = image.shape[:2]
    x = np.linspace(-1.0, 1.0, width, dtype=np.float32)
    y = np.linspace(-1.0, 1.0, height, dtype=np.float32)
    xx, yy = np.meshgrid(x, y)
    radius2 = xx * xx + yy * yy
    vignette = 1.0 - float(strength) * np.clip(radius2, 0.0, 1.8)
    return np.clip(image * np.clip(vignette, 0.2, 1.0), 0.0, 1.0).astype(np.float32)


def demosaic_gray(mono8: np.ndarray, method: str) -> np.ndarray:
    flags = {
        "bilinear": cv2.COLOR_BayerRG2BGR,
        "ea": cv2.COLOR_BayerRG2BGR_EA,
        "vng": cv2.COLOR_BayerRG2BGR_VNG,
    }
    bgr = cv2.cvtColor(mono8, flags.get(method, cv2.COLOR_BayerRG2BGR))
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)


def unsharp_mask(gray: np.ndarray, amount: float, sigma_px: float) -> np.ndarray:
    source = gray.astype(np.float32)
    blurred = cv2.GaussianBlur(source, (0, 0), max(float(sigma_px), 1e-3))
    sharpened = source + float(amount) * (source - blurred)
    return np.clip(np.round(sharpened), 0, 255).astype(np.uint8)


def linearize_gray(gray: np.ndarray, config: ISPConfig) -> np.ndarray:
    encoded = gray.astype(np.float64) / 255.0
    linear = np.power(np.clip(encoded, 0.0, 1.0), max(float(config.gamma), 1e-6))
    return np.clip((linear - config.black_level) / max(float(config.exposure), 1e-9), 0.0, 1.0)
