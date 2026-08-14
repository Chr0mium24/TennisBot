from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ball_trajectory_lab.types import Detection


@dataclass
class StereoFrameSample:
    frame_id: int
    timestamp: float
    left_pixels: np.ndarray = field(repr=False)
    right_pixels: np.ndarray = field(repr=False)
    left_image_path: str | None = None
    right_image_path: str | None = None


@dataclass
class StereoDetectionMatch:
    frame_id: int
    timestamp: float
    left_detection: Detection
    right_detection: Detection
    disparity_px: float
    epipolar_error_px: float
    match_cost: float


@dataclass
class BallObservation3D:
    frame_id: int
    timestamp: float
    x: float
    y: float
    z: float
    confidence: float
    source: str
    reprojection_error_px: float


@dataclass
class BallState3D:
    frame_id: int
    timestamp: float
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    confidence: float
    source: str
    last_observation_age_ms: float
    tracking_status: str
    is_predicted_only: bool
    position_covariance: float
    velocity_covariance: float


@dataclass
class Prediction3D:
    frame_id: int
    timestamp: float
    future_frame_id: int
    x: float
    y: float
    z: float
    confidence: float
    model_type: str
    landing_x: float | None = None
    landing_y: float | None = None
    landing_z: float | None = None
    time_to_landing: float | None = None
    trajectory_points_3d: list[tuple[float, float, float]] | None = None
