from __future__ import annotations

import math

from ball_trajectory_lab.stereo_types import BallState3D, Prediction3D


class ProjectilePredictor3D:
    def __init__(self, horizon_frames: int, fps: float, gravity_mps2: float = 9.81) -> None:
        self.horizon_frames = horizon_frames
        self.fps = fps
        self.gravity_mps2 = gravity_mps2

    def predict(self, state: BallState3D | None) -> Prediction3D | None:
        if state is None:
            return None

        dt = self.horizon_frames / max(self.fps, 1e-6)
        future_x = state.x + state.vx * dt
        future_y = state.y + state.vy * dt
        future_z = state.z + state.vz * dt - 0.5 * self.gravity_mps2 * dt * dt

        landing_time = self._solve_landing_time(state.z, state.vz)
        landing_x: float | None = None
        landing_y: float | None = None
        trajectory_points: list[tuple[float, float, float]] | None = None
        if landing_time is not None:
            landing_x = state.x + state.vx * landing_time
            landing_y = state.y + state.vy * landing_time
            trajectory_points = []
            for index in range(21):
                t = landing_time * index / 20.0
                trajectory_points.append(
                    (
                        state.x + state.vx * t,
                        state.y + state.vy * t,
                        max(0.0, state.z + state.vz * t - 0.5 * self.gravity_mps2 * t * t),
                    )
                )

        return Prediction3D(
            frame_id=state.frame_id,
            timestamp=state.timestamp,
            future_frame_id=state.frame_id + self.horizon_frames,
            x=future_x,
            y=future_y,
            z=future_z,
            confidence=max(0.0, min(1.0, state.confidence - 0.03)),
            model_type="projectile_3d",
            landing_x=landing_x,
            landing_y=landing_y,
            landing_z=0.0 if landing_time is not None else None,
            time_to_landing=landing_time,
            trajectory_points_3d=trajectory_points,
        )

    def _solve_landing_time(self, z0: float, vz0: float) -> float | None:
        g = self.gravity_mps2
        discriminant = vz0 * vz0 + 2.0 * g * z0
        if discriminant < 0:
            return None
        sqrt_d = math.sqrt(discriminant)
        t1 = (vz0 + sqrt_d) / g
        t2 = (vz0 - sqrt_d) / g
        candidates = [value for value in (t1, t2) if value > 0]
        return min(candidates) if candidates else None
