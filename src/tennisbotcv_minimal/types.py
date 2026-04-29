from dataclasses import dataclass, field
from typing import Optional

import numpy as np


@dataclass
class FrameSample:
    frame_id: int
    timestamp: float
    ball_x: Optional[float]
    ball_y: Optional[float]
    image_path: Optional[str] = None
    pixels: Optional[np.ndarray] = field(default=None, repr=False)


@dataclass
class Detection:
    frame_id: int
    timestamp: float
    x: float
    y: float
    confidence: float
    bbox_x: float
    bbox_y: float
    bbox_w: float
    bbox_h: float
    source: str


@dataclass
class Track:
    frame_id: int
    timestamp: float
    track_id: int
    x: float
    y: float
    confidence: float
    lost_count: int


@dataclass
class BallState:
    frame_id: int
    timestamp: float
    x: float
    y: float
    vx: float
    vy: float
    confidence: float
    source: str
    last_observation_age_ms: float
    tracking_status: str
    is_predicted_only: bool
    position_covariance: float
    velocity_covariance: float


@dataclass
class Prediction:
    frame_id: int
    timestamp: float
    future_frame_id: int
    x: float
    y: float
    confidence: float
    model_type: str
    landing_x: Optional[float] = None
    landing_y: Optional[float] = None
    time_to_landing: Optional[float] = None
    trajectory_points: Optional[list[tuple[float, float]]] = None
