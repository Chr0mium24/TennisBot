from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.observations import ObservationSet, ObservationView
from camera_calib_lab.registries.simulators import register_simulator


@dataclass(frozen=True)
class SyntheticSessionSimulator:
    id: str = "synthetic.session"
    name: str = "Synthetic calibration session"

    def simulate(self, config: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": "blocked",
            "reason": "synthetic session generation is registered but not implemented yet",
            "config": config,
        }


register_simulator(SyntheticSessionSimulator())


def synthetic_mono_observations(
    observation_id: str,
    target_type: str,
    image_size: tuple[int, int] = (640, 480),
    view_count: int = 8,
    seed: int = 20260611,
    noise_px: float = 0.05,
) -> tuple[ObservationSet, dict[str, Any]]:
    rng = np.random.default_rng(seed)
    object_points = planar_grid_points(cols=6, rows=5, spacing_m=0.04)
    width, height = image_size
    camera_matrix = np.asarray(
        [
            [620.0, 0.0, width / 2.0],
            [0.0, 615.0, height / 2.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    dist_coeffs = np.zeros((5, 1), dtype=np.float64)
    views: list[ObservationView] = []
    poses = []
    for index in range(view_count):
        angle = index - (view_count - 1) / 2.0
        rvec = np.asarray([0.04 * angle, -0.03 * angle, 0.015 * angle], dtype=np.float64)
        tvec = np.asarray(
            [
                0.015 * np.sin(index),
                0.012 * np.cos(index * 0.7),
                0.75 + 0.025 * index,
            ],
            dtype=np.float64,
        )
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        image_points = projected.reshape(-1, 2) + rng.normal(0.0, noise_px, size=(len(object_points), 2))
        views.append(
            ObservationView(
                view_id=f"view{index + 1:03d}",
                camera_id="cam1",
                frame_paths=(),
                object_points=tuple(tuple(float(coord) for coord in row) for row in object_points.tolist()),
                image_points=tuple((float(row[0]), float(row[1])) for row in image_points.tolist()),
                ids=tuple(range(len(object_points))),
                quality={"synthetic_noise_px": float(noise_px)},
            )
        )
        poses.append({"rvec": rvec.tolist(), "tvec": tvec.tolist()})
    ground_truth = {
        "camera_matrix": camera_matrix.tolist(),
        "dist_coeffs": dist_coeffs.reshape(-1).tolist(),
        "poses": poses,
        "image_size": list(image_size),
    }
    observations = ObservationSet(
        observation_id=observation_id,
        target_type=target_type,
        topology="mono",
        image_size=image_size,
        views=tuple(views),
        metadata={"source": "synthetic", "seed": int(seed)},
    )
    return observations, ground_truth


def planar_grid_points(cols: int, rows: int, spacing_m: float) -> np.ndarray:
    points = np.zeros((cols * rows, 3), dtype=np.float32)
    for row in range(rows):
        for col in range(cols):
            index = row * cols + col
            points[index, 0] = (col - (cols - 1) / 2.0) * spacing_m
            points[index, 1] = (row - (rows - 1) / 2.0) * spacing_m
    return points
