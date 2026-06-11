from __future__ import annotations

import numpy as np

from ball_trajectory_lab.stereo_types import BallObservation3D, BallState3D


class KalmanStateEstimator3D:
    def __init__(self, process_noise: float = 1.0, measurement_noise: float = 0.05, default_dt: float = 1.0 / 30.0) -> None:
        self.process_noise = process_noise
        self.measurement_noise = measurement_noise
        self.default_dt = default_dt
        self.state = np.zeros((6, 1))
        self.covariance = np.eye(6) * 10.0
        self.initialized = False
        self.last_timestamp: float | None = None
        self.last_frame_id: int = -1
        self.last_confidence: float = 0.0

    def update(self, observation: BallObservation3D | None, timestamp: float, frame_id: int) -> BallState3D | None:
        dt = self.default_dt
        if self.last_timestamp is not None and timestamp > self.last_timestamp:
            dt = timestamp - self.last_timestamp

        if self.initialized:
            self._predict(dt)

        if observation is not None:
            if not self.initialized:
                self._init(observation)
            else:
                self._correct(observation)
            self.last_confidence = observation.confidence
            tracking_status = "tracked"
            predicted_only = False
            observation_age_ms = 0.0
            source = observation.source
        else:
            if not self.initialized:
                return None
            tracking_status = "coasting"
            predicted_only = True
            observation_age_ms = dt * 1000.0
            self.last_confidence = max(0.0, self.last_confidence - 0.1)
            source = "stereo_coasting"

        self.last_timestamp = timestamp
        self.last_frame_id = frame_id
        return BallState3D(
            frame_id=frame_id,
            timestamp=timestamp,
            x=float(self.state[0, 0]),
            y=float(self.state[1, 0]),
            z=float(self.state[2, 0]),
            vx=float(self.state[3, 0]),
            vy=float(self.state[4, 0]),
            vz=float(self.state[5, 0]),
            confidence=self.last_confidence,
            source=source,
            last_observation_age_ms=observation_age_ms,
            tracking_status=tracking_status,
            is_predicted_only=predicted_only,
            position_covariance=float(np.trace(self.covariance[:3, :3])),
            velocity_covariance=float(np.trace(self.covariance[3:, 3:])),
        )

    def _init(self, observation: BallObservation3D) -> None:
        self.state[:, 0] = [observation.x, observation.y, observation.z, 0.0, 0.0, 0.0]
        self.covariance = np.eye(6) * 5.0
        self.initialized = True

    def _predict(self, dt: float) -> None:
        F = np.eye(6)
        F[0, 3] = dt
        F[1, 4] = dt
        F[2, 5] = dt
        q = self.process_noise
        Q = np.eye(6) * q
        Q[0, 0] = dt**4 / 4 * q
        Q[1, 1] = dt**4 / 4 * q
        Q[2, 2] = dt**4 / 4 * q
        Q[3, 3] = dt**2 * q
        Q[4, 4] = dt**2 * q
        Q[5, 5] = dt**2 * q
        self.state = F @ self.state
        self.covariance = F @ self.covariance @ F.T + Q

    def _correct(self, observation: BallObservation3D) -> None:
        H = np.zeros((3, 6))
        H[0, 0] = 1.0
        H[1, 1] = 1.0
        H[2, 2] = 1.0
        R = np.eye(3) * self.measurement_noise
        z = np.array([[observation.x], [observation.y], [observation.z]])
        innovation = z - H @ self.state
        S = H @ self.covariance @ H.T + R
        K = self.covariance @ H.T @ np.linalg.inv(S)
        self.state = self.state + K @ innovation
        self.covariance = (np.eye(6) - K @ H) @ self.covariance
