from __future__ import annotations

from tennisbotcv_minimal.types import BallState, Prediction


class LinearPredictor:
    def __init__(self, horizon_frames: int) -> None:
        self.horizon_frames = horizon_frames

    def predict(self, state: BallState | None) -> Prediction | None:
        if state is None:
            return None

        dt = self.horizon_frames * 0.04
        return Prediction(
            frame_id=state.frame_id,
            timestamp=state.timestamp,
            future_frame_id=state.frame_id + self.horizon_frames,
            x=state.x + state.vx * dt,
            y=state.y + state.vy * dt,
            confidence=max(0.0, min(1.0, state.confidence - 0.05)),
            model_type="linear_extrapolation",
        )
