from __future__ import annotations

from pathlib import Path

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
