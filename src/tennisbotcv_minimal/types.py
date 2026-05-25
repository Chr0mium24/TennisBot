from dataclasses import dataclass, field

import numpy as np


@dataclass
class FrameSample:
    frame_id: int
    timestamp: float
    pixels: np.ndarray | None = field(default=None, repr=False)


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
