from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CaptureSettings:
    width_px: int
    height_px: int
    fps: float
    pixel_format: str = "MJPG"
