from __future__ import annotations

from dataclasses import dataclass
import math

from tennisbotcv_minimal.stereo_geometry import disparity_px, epipolar_error_rectified
from tennisbotcv_minimal.stereo_types import StereoDetectionMatch
from tennisbotcv_minimal.types import Detection


@dataclass
class StereoPairingSpec:
    max_epipolar_error_px: float = 3.0
    min_disparity_px: float = 1.0
    max_disparity_px: float = 300.0
    temporal_weight: float = 0.25


class StereoDetectionFuser:
    def __init__(self, spec: StereoPairingSpec) -> None:
        self.spec = spec
        self.previous_match: StereoDetectionMatch | None = None

    def select_match(
        self,
        frame_id: int,
        timestamp: float,
        left_detections: list[Detection],
        right_detections: list[Detection],
    ) -> StereoDetectionMatch | None:
        best_match: StereoDetectionMatch | None = None
        best_cost = float("inf")

        for left in left_detections:
            for right in right_detections:
                epi_error = epipolar_error_rectified((left.x, left.y), (right.x, right.y))
                if epi_error > self.spec.max_epipolar_error_px:
                    continue

                disparity = disparity_px((left.x, left.y), (right.x, right.y))
                if disparity < self.spec.min_disparity_px or disparity > self.spec.max_disparity_px:
                    continue

                cost = epi_error - 0.5 * (left.confidence + right.confidence)
                if self.previous_match is not None:
                    temporal_cost = math.dist(
                        (left.x, left.y, right.x, right.y),
                        (
                            self.previous_match.left_detection.x,
                            self.previous_match.left_detection.y,
                            self.previous_match.right_detection.x,
                            self.previous_match.right_detection.y,
                        ),
                    )
                    cost += self.spec.temporal_weight * temporal_cost

                if cost >= best_cost:
                    continue

                best_cost = cost
                best_match = StereoDetectionMatch(
                    frame_id=frame_id,
                    timestamp=timestamp,
                    left_detection=left,
                    right_detection=right,
                    disparity_px=disparity,
                    epipolar_error_px=epi_error,
                    match_cost=cost,
                )

        self.previous_match = best_match
        return best_match
