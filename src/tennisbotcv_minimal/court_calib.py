from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class CalibratorSpec:
    pixel_points: list[tuple[float, float]]
    world_points: list[tuple[float, float]]


class CourtCalibrator:
    def __init__(self, spec: CalibratorSpec) -> None:
        self.spec = spec
        src = np.array([list(p) for p in spec.pixel_points], dtype=np.float32)
        dst = np.array([list(p) for p in spec.world_points], dtype=np.float32)
        self.H, self._mask = cv2.findHomography(src, dst)
        if self.H is None:
            raise ValueError("Failed to compute homography (degenerate points)")

    def pixel_to_world(self, px: float, py: float) -> tuple[float, float]:
        pt = np.array([[[px, py]]], dtype=np.float32)
        world = cv2.perspectiveTransform(pt, self.H)
        return float(world[0, 0, 0]), float(world[0, 0, 1])
