from __future__ import annotations

from tennisbotcv_minimal.types import BallState, Track


class StateEstimator:
    def __init__(self) -> None:
        self.last_track: Track | None = None

    def update(self, track: Track | None) -> BallState | None:
        if track is None:
            return None

        vx = 0.0
        vy = 0.0
        if self.last_track is not None:
            dt = track.timestamp - self.last_track.timestamp
            if dt > 0:
                vx = (track.x - self.last_track.x) / dt
                vy = (track.y - self.last_track.y) / dt

        self.last_track = track
        return BallState(
            frame_id=track.frame_id,
            timestamp=track.timestamp,
            x=track.x,
            y=track.y,
            vx=vx,
            vy=vy,
            confidence=track.confidence,
            source="single_camera",
            last_observation_age_ms=float(track.lost_count * 40),
            tracking_status="tracked" if track.lost_count == 0 else "coasting",
            is_predicted_only=track.lost_count > 0,
            position_covariance=1.0 + track.lost_count,
            velocity_covariance=5.0 + track.lost_count,
        )
