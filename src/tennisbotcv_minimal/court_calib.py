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
        self.H_inv = np.linalg.inv(self.H)

    def pixel_to_world(self, px: float, py: float) -> tuple[float, float]:
        pt = np.array([[[px, py]]], dtype=np.float32)
        world = cv2.perspectiveTransform(pt, self.H)
        return float(world[0, 0, 0]), float(world[0, 0, 1])

    def pixel_to_world_full(self, px: float, py: float, vx_px: float, vy_px: float) -> tuple[float, float, float, float]:
        wx, wy = self.pixel_to_world(px, py)
        eps = 1.0
        wx_x, wy_x = self.pixel_to_world(px + eps, py)
        wx_y, wy_y = self.pixel_to_world(px, py + eps)
        jacobian = np.array([
            [(wx_x - wx) / eps, (wx_y - wx) / eps],
            [(wy_x - wy) / eps, (wy_y - wy) / eps],
        ])
        v_world = jacobian @ np.array([vx_px, vy_px])
        return wx, wy, float(v_world[0]), float(v_world[1])

    def world_to_pixel(self, wx: float, wy: float) -> tuple[float, float]:
        pt = np.array([[[wx, wy]]], dtype=np.float32)
        pixel = cv2.perspectiveTransform(pt, self.H_inv)
        return float(pixel[0, 0, 0]), float(pixel[0, 0, 1])
