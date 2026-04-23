from __future__ import annotations

from tennisbotcv_minimal.types import Detection, FrameSample


class DummyBallDetector:
    def __init__(self, confidence_threshold: float) -> None:
        self.confidence_threshold = confidence_threshold

    def detect(self, sample: FrameSample) -> Detection | None:
        if sample.ball_x is None or sample.ball_y is None:
            return None

        confidence = 0.95
        if confidence < self.confidence_threshold:
            return None

        return Detection(
            frame_id=sample.frame_id,
            timestamp=sample.timestamp,
            x=sample.ball_x,
            y=sample.ball_y,
            confidence=confidence,
        )
