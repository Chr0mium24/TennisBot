from __future__ import annotations

import math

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
            landing_x=None,
            landing_y=None,
            time_to_landing=None,
            trajectory_points=None,
        )


class ProjectilePredictor:
    def __init__(
        self,
        horizon_frames: int,
        gravity: float,
        y_ground: float | None = None,
    ) -> None:
        self.horizon_frames = horizon_frames
        self.gravity = gravity
        self.y_ground = y_ground

    def predict(self, state: BallState | None) -> Prediction | None:
        if state is None:
            return None

        x0 = state.x
        y0 = state.y
        vx = state.vx
        vy = state.vy
        g = self.gravity
        yg = self.y_ground if self.y_ground is not None else state.y

        landing_x: float | None = None
        landing_y: float | None = None
        time_to_landing: float | None = None
        trajectory_points: list[tuple[float, float]] | None = None

        if self._will_land(y0, vy, g, yg):
            time_to_landing_val = self._solve_landing_time(y0, vy, g, yg)
            if time_to_landing_val is not None and time_to_landing_val > 0:
                time_to_landing = time_to_landing_val
                landing_x = x0 + vx * time_to_landing_val
                landing_y = yg

                steps = 20
                trajectory_points = []
                for i in range(steps + 1):
                    t = time_to_landing_val * i / steps
                    trajectory_points.append((x0 + vx * t, y0 + vy * t + 0.5 * g * t * t))

        dt = self.horizon_frames * 0.04
        future_x = x0 + vx * dt + (0.5 * g * dt * dt if g != 0 else 0)
        future_y_px = y0 + vy * dt
        future_y = future_y_px + (0.5 * g * dt * dt if g != 0 else 0)

        return Prediction(
            frame_id=state.frame_id,
            timestamp=state.timestamp,
            future_frame_id=state.frame_id + self.horizon_frames,
            x=future_x,
            y=future_y,
            confidence=max(0.0, min(1.0, state.confidence - 0.05)),
            model_type="projectile",
            landing_x=landing_x,
            landing_y=landing_y,
            time_to_landing=time_to_landing,
            trajectory_points=trajectory_points,
        )

    def _will_land(self, y0: float, vy: float, g: float, y_ground: float) -> bool:
        if g >= 0:
            return vy > 0 and y0 > y_ground
        discriminant = vy * vy - 2 * g * (y0 - y_ground)
        return discriminant >= 0

    def _solve_landing_time(self, y0: float, vy: float, g: float, y_ground: float) -> float | None:
        if abs(g) < 1e-9:
            if abs(vy) < 1e-9:
                return None
            t = (y_ground - y0) / vy
            return t if t > 0 else None

        discriminant = vy * vy - 2 * g * (y0 - y_ground)
        if discriminant < 0:
            return None

        sqrt_d = math.sqrt(discriminant)
        t1 = (-vy + sqrt_d) / g
        t2 = (-vy - sqrt_d) / g

        candidates = [t for t in (t1, t2) if t > 0]
        return min(candidates) if candidates else None
