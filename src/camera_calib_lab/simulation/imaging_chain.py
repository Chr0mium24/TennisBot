from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np


@dataclass(frozen=True)
class ImagingChainConfig:
    gaussian_blur_px: float = 0.0
    motion_blur_px: int = 0
    exposure_scale: float = 1.0
    gamma: float = 1.0
    sensor_noise_std: float = 0.0
    jpeg_quality: int = 100
    screen_refraction_px: float = 0.0

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "gaussian_blur_px": float(self.gaussian_blur_px),
            "motion_blur_px": int(self.motion_blur_px),
            "exposure_scale": float(self.exposure_scale),
            "gamma": float(self.gamma),
            "sensor_noise_std": float(self.sensor_noise_std),
            "jpeg_quality": int(self.jpeg_quality),
            "screen_refraction_px": float(self.screen_refraction_px),
        }


def apply_imaging_chain(
    image: np.ndarray,
    config: ImagingChainConfig,
    seed: int | None = None,
) -> np.ndarray:
    if image.dtype != np.uint8:
        raise ValueError("imaging chain expects uint8 input")
    output = image.copy()
    if config.screen_refraction_px > 0:
        output = apply_screen_refraction(output, config.screen_refraction_px)
    if config.gaussian_blur_px > 0:
        output = apply_gaussian_blur(output, config.gaussian_blur_px)
    if config.motion_blur_px > 1:
        output = apply_motion_blur(output, config.motion_blur_px)
    output = apply_response(output, config.exposure_scale, config.gamma)
    if config.sensor_noise_std > 0:
        output = apply_sensor_noise(output, config.sensor_noise_std, seed)
    if config.jpeg_quality < 100:
        output = apply_jpeg_roundtrip(output, config.jpeg_quality)
    return output


def write_degraded_image(
    input_path: Path,
    output_path: Path,
    config: ImagingChainConfig,
    seed: int | None = None,
) -> dict[str, Any]:
    image = cv2.imread(str(input_path), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise ValueError(f"unreadable image: {input_path}")
    degraded = apply_imaging_chain(image, config, seed=seed)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output_path), degraded):
        raise RuntimeError(f"failed to write degraded image: {output_path}")
    return {
        "kind": "degraded_image",
        "source": str(input_path),
        "path": str(output_path),
        "seed": seed,
        "imaging_chain": config.to_json_dict(),
    }


def apply_gaussian_blur(image: np.ndarray, sigma_px: float) -> np.ndarray:
    kernel = max(3, int(round(sigma_px * 6.0)) | 1)
    return cv2.GaussianBlur(image, (kernel, kernel), sigmaX=float(sigma_px), sigmaY=float(sigma_px))


def apply_motion_blur(image: np.ndarray, length_px: int) -> np.ndarray:
    length = max(2, int(length_px))
    kernel = np.zeros((length, length), dtype=np.float32)
    kernel[length // 2, :] = 1.0 / length
    return cv2.filter2D(image, ddepth=-1, kernel=kernel)


def apply_response(image: np.ndarray, exposure_scale: float, gamma: float) -> np.ndarray:
    values = image.astype(np.float32) / 255.0
    if gamma <= 0:
        raise ValueError("gamma must be positive")
    values = np.clip(values * float(exposure_scale), 0.0, 1.0)
    values = np.power(values, 1.0 / float(gamma))
    return np.clip(np.round(values * 255.0), 0, 255).astype(np.uint8)


def apply_sensor_noise(image: np.ndarray, std: float, seed: int | None = None) -> np.ndarray:
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, float(std), size=image.shape)
    values = image.astype(np.float32) + noise
    return np.clip(np.round(values), 0, 255).astype(np.uint8)


def apply_jpeg_roundtrip(image: np.ndarray, quality: int) -> np.ndarray:
    clamped_quality = min(100, max(1, int(quality)))
    ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), clamped_quality])
    if not ok:
        raise RuntimeError("failed to encode JPEG degradation")
    decoded = cv2.imdecode(encoded, cv2.IMREAD_UNCHANGED)
    if decoded is None:
        raise RuntimeError("failed to decode JPEG degradation")
    return decoded


def apply_screen_refraction(image: np.ndarray, amplitude_px: float) -> np.ndarray:
    height, width = image.shape[:2]
    x, y = np.meshgrid(np.arange(width, dtype=np.float32), np.arange(height, dtype=np.float32))
    amplitude = float(amplitude_px)
    map_x = x + amplitude * np.sin(y / max(height, 1) * np.pi * 4.0)
    map_y = y + amplitude * np.sin(x / max(width, 1) * np.pi * 3.0)
    return cv2.remap(image, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
