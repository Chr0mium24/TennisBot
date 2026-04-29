from __future__ import annotations

import numpy as np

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
        return self._make_state(track, vx, vy, 1.0 + track.lost_count, 5.0 + track.lost_count)

    def _make_state(self, track: Track, vx: float, vy: float, pos_cov: float, vel_cov: float) -> BallState:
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
            position_covariance=pos_cov,
            velocity_covariance=vel_cov,
        )


class KalmanStateEstimator(StateEstimator):
    def __init__(self, process_noise: float = 1.0, measurement_noise: float = 0.5) -> None:
        super().__init__()
        self.process_noise = process_noise
        self.measurement_noise = measurement_noise
        self.x = np.zeros((4, 1))
        self.P = np.eye(4) * 10.0
        self.initialized = False

    def update(self, track: Track | None) -> BallState | None:
        if track is None:
            return self._predict_only()

        dt = 0.04
        if self.last_track is not None and track.timestamp > self.last_track.timestamp:
            dt = track.timestamp - self.last_track.timestamp

        self._predict(dt)

        if track.lost_count == 0:
            self._update(dt, track.x, track.y)
        elif not self.initialized:
            self._init(track.x, track.y)

        self.last_track = track

        pos_cov = float(np.trace(self.P[:2, :2]))
        vel_cov = float(np.trace(self.P[2:, 2:]))
        vx = float(self.x[2, 0])
        vy = float(self.x[3, 0])
        return self._make_state(track, vx, vy, pos_cov, vel_cov)

    def _init(self, px: float, py: float) -> None:
        self.x[0, 0] = px
        self.x[1, 0] = py
        self.x[2, 0] = 0.0
        self.x[3, 0] = 0.0
        self.P = np.eye(4) * 10.0
        self.initialized = True

    def _predict(self, dt: float) -> None:
        F = np.array([
            [1, 0, dt, 0],
            [0, 1, 0, dt],
            [0, 0, 1, 0],
            [0, 0, 0, 1],
        ])
        q = self.process_noise
        Q = np.array([
            [dt**4 / 4, 0, dt**3 / 2, 0],
            [0, dt**4 / 4, 0, dt**3 / 2],
            [dt**3 / 2, 0, dt**2, 0],
            [0, dt**3 / 2, 0, dt**2],
        ]) * q

        self.x = F @ self.x
        self.P = F @ self.P @ F.T + Q

    def _update(self, dt: float, px: float, py: float) -> None:
        if not self.initialized:
            self._init(px, py)
            return

        H = np.array([
            [1, 0, 0, 0],
            [0, 1, 0, 0],
        ])
        R = np.eye(2) * self.measurement_noise
        z = np.array([[px], [py]])

        y = z - H @ self.x
        S = H @ self.P @ H.T + R
        K = self.P @ H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.P = (np.eye(4) - K @ H) @ self.P

    def _predict_only(self) -> BallState | None:
        if not self.initialized or self.last_track is None:
            return None

        dt = 0.04
        self._predict(dt)

        pos_cov = float(np.trace(self.P[:2, :2]))
        vel_cov = float(np.trace(self.P[2:, 2:]))
        vx = float(self.x[2, 0])
        vy = float(self.x[3, 0])

        self.last_track = Track(
            frame_id=self.last_track.frame_id + 1,
            timestamp=self.last_track.timestamp,
            track_id=self.last_track.track_id,
            x=float(self.x[0, 0]),
            y=float(self.x[1, 0]),
            confidence=max(0.0, self.last_track.confidence - 0.2),
            lost_count=self.last_track.lost_count + 1,
        )
        return self._make_state(self.last_track, vx, vy, pos_cov, vel_cov)
