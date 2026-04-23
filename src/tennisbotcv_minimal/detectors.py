from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from tennisbotcv_minimal.io_utils import load_ppm_pixels
from tennisbotcv_minimal.types import Detection, FrameSample


class BallDetector:
    def detect(self, sample: FrameSample) -> Detection | None:
        raise NotImplementedError


class GroundTruthBallDetector(BallDetector):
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


class ColorThresholdBallDetector(BallDetector):
    def __init__(
        self,
        confidence_threshold: float,
        red_min: int,
        green_min: int,
        blue_max: int,
    ) -> None:
        self.confidence_threshold = confidence_threshold
        self.red_min = red_min
        self.green_min = green_min
        self.blue_max = blue_max

    def detect(self, sample: FrameSample) -> Detection | None:
        if not sample.image_path:
            return None

        width, _height, pixels = load_ppm_pixels(Path(sample.image_path))
        xs: list[int] = []
        ys: list[int] = []

        for index, (red, green, blue) in enumerate(pixels):
            if red >= self.red_min and green >= self.green_min and blue <= self.blue_max:
                xs.append(index % width)
                ys.append(index // width)

        if not xs:
            return None

        confidence = min(1.0, len(xs) / 25.0)
        if confidence < self.confidence_threshold:
            return None

        return Detection(
            frame_id=sample.frame_id,
            timestamp=sample.timestamp,
            x=sum(xs) / len(xs),
            y=sum(ys) / len(ys),
            confidence=confidence,
        )


@dataclass
class DetectorSpec:
    kind: str
    confidence_threshold: float
    red_min: int = 220
    green_min: int = 180
    blue_max: int = 120


def build_detector(spec: DetectorSpec) -> BallDetector:
    if spec.kind == "ground_truth":
        return GroundTruthBallDetector(spec.confidence_threshold)
    if spec.kind == "color_threshold":
        return ColorThresholdBallDetector(
            confidence_threshold=spec.confidence_threshold,
            red_min=spec.red_min,
            green_min=spec.green_min,
            blue_max=spec.blue_max,
        )
    raise ValueError(f"Unsupported detector type: {spec.kind}")
