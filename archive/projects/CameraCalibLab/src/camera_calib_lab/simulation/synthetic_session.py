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
        topology = str(config.get("topology", "mono"))
        target_type = str(config.get("target_type", "checkerboard"))
        image_size = tuple(config.get("image_size", (640, 480)))
        seed = int(config.get("seed", 20260611))
        noise_px = float(config.get("noise_px", 0.05))
        observation_id = str(config.get("observation_id", f"synthetic.session:{topology}"))
        if topology == "mono":
            observations, ground_truth = synthetic_mono_observations(
                observation_id=observation_id,
                target_type=target_type,
                image_size=(int(image_size[0]), int(image_size[1])),
                view_count=int(config.get("view_count", 8)),
                seed=seed,
                noise_px=noise_px,
            )
        elif topology == "stereo":
            observations, ground_truth = synthetic_stereo_observations(
                observation_id=observation_id,
                target_type=target_type,
                image_size=(int(image_size[0]), int(image_size[1])),
                pair_count=int(config.get("pair_count", 8)),
                seed=seed,
                noise_px=noise_px,
                baseline_m=float(config.get("baseline_m", 0.08)),
            )
        else:
            raise ValueError(f"unsupported synthetic topology: {topology}")
        return {
            "status": "ready",
            "config": config,
            "observations": observations.to_json_dict(),
            "ground_truth": ground_truth,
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


def synthetic_stereo_observations(
    observation_id: str,
    target_type: str,
    image_size: tuple[int, int] = (640, 480),
    pair_count: int = 8,
    seed: int = 20260611,
    noise_px: float = 0.05,
    baseline_m: float = 0.08,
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
    for index in range(pair_count):
        angle = index - (pair_count - 1) / 2.0
        left_rvec = np.asarray([0.035 * angle, -0.025 * angle, 0.012 * angle], dtype=np.float64)
        left_tvec = np.asarray(
            [
                0.012 * np.sin(index),
                0.010 * np.cos(index * 0.7),
                0.85 + 0.025 * index,
            ],
            dtype=np.float64,
        )
        right_rvec = left_rvec.copy()
        right_tvec = left_tvec - np.asarray([baseline_m, 0.0, 0.0], dtype=np.float64)
        left_image = project_with_noise(object_points, left_rvec, left_tvec, camera_matrix, dist_coeffs, rng, noise_px)
        right_image = project_with_noise(object_points, right_rvec, right_tvec, camera_matrix, dist_coeffs, rng, noise_px)
        view_id = f"view{index + 1:03d}"
        common_kwargs = {
            "view_id": view_id,
            "frame_paths": (),
            "object_points": tuple(tuple(float(coord) for coord in row) for row in object_points.tolist()),
            "ids": tuple(range(len(object_points))),
            "quality": {"synthetic_noise_px": float(noise_px)},
        }
        views.append(
            ObservationView(
                camera_id="left",
                image_points=tuple((float(row[0]), float(row[1])) for row in left_image.tolist()),
                **common_kwargs,
            )
        )
        views.append(
            ObservationView(
                camera_id="right",
                image_points=tuple((float(row[0]), float(row[1])) for row in right_image.tolist()),
                **common_kwargs,
            )
        )
        poses.append({"left_rvec": left_rvec.tolist(), "left_tvec": left_tvec.tolist(), "right_tvec": right_tvec.tolist()})
    ground_truth = {
        "left_camera_matrix": camera_matrix.tolist(),
        "right_camera_matrix": camera_matrix.tolist(),
        "dist_coeffs": dist_coeffs.reshape(-1).tolist(),
        "translation_left_to_right": [-baseline_m, 0.0, 0.0],
        "baseline_m": baseline_m,
        "poses": poses,
        "image_size": list(image_size),
    }
    observations = ObservationSet(
        observation_id=observation_id,
        target_type=target_type,
        topology="stereo",
        image_size=image_size,
        views=tuple(views),
        metadata={"source": "synthetic", "seed": int(seed), "baseline_m": float(baseline_m)},
    )
    return observations, ground_truth


def project_with_noise(
    object_points: np.ndarray,
    rvec: np.ndarray,
    tvec: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rng: np.random.Generator,
    noise_px: float,
) -> np.ndarray:
    projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
    return projected.reshape(-1, 2) + rng.normal(0.0, noise_px, size=(len(object_points), 2))


def planar_grid_points(cols: int, rows: int, spacing_m: float) -> np.ndarray:
    points = np.zeros((cols * rows, 3), dtype=np.float32)
    for row in range(rows):
        for col in range(cols):
            index = row * cols + col
            points[index, 0] = (col - (cols - 1) / 2.0) * spacing_m
            points[index, 1] = (row - (rows - 1) / 2.0) * spacing_m
    return points
