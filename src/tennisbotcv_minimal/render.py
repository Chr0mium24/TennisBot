from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from tennisbotcv_minimal.types import BallState, Detection, FrameSample, Prediction, Track


class FrameRenderer:
    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height

    def render(
        self,
        output_path: Path,
        sample: FrameSample,
        detection: Detection | None,
        track: Track | None,
        state: BallState | None,
        prediction: Prediction | None,
    ) -> None:
        pixels = [[(18, 18, 24) for _ in range(self.width)] for _ in range(self.height)]

        if sample.ball_x is not None and sample.ball_y is not None:
            self._draw_point(pixels, int(sample.ball_x), int(sample.ball_y), (240, 210, 60), radius=2)
        if detection is not None:
            self._draw_box(
                pixels,
                int(detection.bbox_x),
                int(detection.bbox_y),
                int(detection.bbox_w),
                int(detection.bbox_h),
                (255, 180, 0),
            )
            self._draw_point(pixels, int(detection.x), int(detection.y), (255, 210, 0), radius=5)
        if track is not None:
            self._draw_point(pixels, int(track.x), int(track.y), (0, 180, 255), radius=3)
        if prediction is not None:
            self._draw_point(pixels, int(prediction.x), int(prediction.y), (255, 80, 80), radius=4)
        if state is not None:
            self._draw_velocity_hint(pixels, int(state.x), int(state.y), state.vx, state.vy)

        self._write_ppm(output_path, pixels)

    def _draw_point(self, pixels, x: int, y: int, color, radius: int) -> None:
        for yy in range(max(0, y - radius), min(self.height, y + radius + 1)):
            for xx in range(max(0, x - radius), min(self.width, x + radius + 1)):
                if (xx - x) ** 2 + (yy - y) ** 2 <= radius ** 2:
                    pixels[yy][xx] = color

    def _draw_box(self, pixels, x: int, y: int, w: int, h: int, color) -> None:
        if w <= 0 or h <= 0:
            return
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.width - 1, x + w - 1)
        y1 = min(self.height - 1, y + h - 1)
        for xx in range(x0, x1 + 1):
            pixels[y0][xx] = color
            pixels[y1][xx] = color
        for yy in range(y0, y1 + 1):
            pixels[yy][x0] = color
            pixels[yy][x1] = color

    def _draw_velocity_hint(self, pixels, x: int, y: int, vx: float, vy: float) -> None:
        target_x = max(0, min(self.width - 1, int(x + vx * 0.02)))
        target_y = max(0, min(self.height - 1, int(y + vy * 0.02)))
        steps = max(abs(target_x - x), abs(target_y - y), 1)
        for step in range(steps + 1):
            xx = x + (target_x - x) * step // steps
            yy = y + (target_y - y) * step // steps
            pixels[yy][xx] = (120, 255, 120)

    def _write_ppm(self, output_path: Path, pixels) -> None:
        with output_path.open("wb") as handle:
            handle.write(f"P6\n{self.width} {self.height}\n255\n".encode("ascii"))
            for row in pixels:
                for red, green, blue in row:
                    handle.write(bytes((red, green, blue)))


class VideoRenderer:
    def __init__(self, output_path: Path, fps: float, width: int, height: int) -> None:
        self.writer = cv2.VideoWriter(
            str(output_path),
            cv2.VideoWriter_fourcc(*"mp4v"),
            fps,
            (width, height),
        )
        self.width = width
        self.height = height
        self.track_history: list[tuple[int, int]] = []

    def render(
        self,
        frame: np.ndarray,
        sample: FrameSample,
        detection: Detection | None,
        track: Track | None,
        state: BallState | None,
        prediction: Prediction | None,
    ) -> None:
        overlay = frame.copy()
        h, w = overlay.shape[:2]
        scale_x = w / max(self.width, 1)
        scale_y = h / max(self.height, 1)

        if detection is not None:
            dx = int(detection.x * scale_x)
            dy = int(detection.y * scale_y)
            cv2.circle(overlay, (dx, dy), max(3, int(5 * scale_x)), (0, 215, 255), -1)
            bx = int(detection.bbox_x * scale_x)
            by = int(detection.bbox_y * scale_y)
            bw = int(detection.bbox_w * scale_x)
            bh = int(detection.bbox_h * scale_y)
            cv2.rectangle(overlay, (bx, by), (bx + bw, by + bh), (0, 180, 255), 1)

        if track is not None:
            tx = int(track.x * scale_x)
            ty = int(track.y * scale_y)
            self.track_history.append((tx, ty))
            if len(self.track_history) > 50:
                self.track_history.pop(0)
            for i in range(1, len(self.track_history)):
                cv2.line(overlay, self.track_history[i - 1], self.track_history[i], (0, 180, 255), 1)
            cv2.circle(overlay, (tx, ty), 3, (0, 180, 255), -1)

        if state is not None:
            sx = int(state.x * scale_x)
            sy = int(state.y * scale_y)
            ex = int(sx + state.vx * 0.02 * scale_x)
            ey = int(sy + state.vy * 0.02 * scale_y)
            cv2.arrowedLine(overlay, (sx, sy), (ex, ey), (120, 255, 120), 1, tipLength=0.3)

        if prediction is not None:
            px = int(prediction.x * scale_x)
            py = int(prediction.y * scale_y)
            cv2.circle(overlay, (px, py), max(2, int(4 * scale_x)), (80, 80, 255), -1)
            if prediction.trajectory_points is not None:
                pts = [
                    (int(x * scale_x), int(y * scale_y))
                    for x, y in prediction.trajectory_points
                ]
                for i in range(1, len(pts)):
                    cv2.line(overlay, pts[i - 1], pts[i], (80, 200, 255), 1)
            if prediction.landing_x is not None and prediction.landing_y is not None:
                lx = int(prediction.landing_x * scale_x)
                ly = int(prediction.landing_y * scale_y)
                cv2.drawMarker(
                    overlay, (lx, ly), (80, 80, 255),
                    cv2.MARKER_CROSS, max(4, int(6 * scale_x)), 1,
                )

        cv2.putText(
            overlay,
            f"frame={sample.frame_id} t={sample.timestamp:.3f}s",
            (4, max(10, h - 6)),
            cv2.FONT_HERSHEY_PLAIN,
            1.0,
            (220, 220, 220),
            1,
        )

        cv2.addWeighted(overlay, 0.85, frame, 0.15, 0, dst=frame)
        frame[:] = overlay[:]

        self.writer.write(frame)

    def release(self) -> None:
        self.writer.release()
