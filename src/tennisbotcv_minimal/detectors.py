from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tennisbotcv_minimal.io_utils import load_detection_map, load_ppm_pixels
from tennisbotcv_minimal.types import Detection, FrameSample


class BallDetector:
    def detect_all(self, sample: FrameSample) -> list[Detection]:
        raise NotImplementedError


class GroundTruthBallDetector(BallDetector):
    def __init__(self, confidence_threshold: float) -> None:
        self.confidence_threshold = confidence_threshold

    def detect_all(self, sample: FrameSample) -> list[Detection]:
        if sample.ball_x is None or sample.ball_y is None:
            return []

        confidence = 0.95
        if confidence < self.confidence_threshold:
            return []

        return [
            Detection(
                frame_id=sample.frame_id,
                timestamp=sample.timestamp,
                x=sample.ball_x,
                y=sample.ball_y,
                confidence=confidence,
                bbox_x=sample.ball_x - 2.0,
                bbox_y=sample.ball_y - 2.0,
                bbox_w=4.0,
                bbox_h=4.0,
                source="ground_truth",
            )
        ]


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

    def detect_all(self, sample: FrameSample) -> list[Detection]:
        if sample.pixels is not None:
            return self._detect_from_ndarray(sample)
        if not sample.image_path:
            return []
        return self._detect_from_ppm(sample)

    def _detect_from_ndarray(self, sample: FrameSample) -> list[Detection]:
        bgr = sample.pixels
        height, width = bgr.shape[:2]
        blue = bgr[:, :, 0].astype(np.int32)
        green = bgr[:, :, 1].astype(np.int32)
        red = bgr[:, :, 2].astype(np.int32)

        mask = (red >= self.red_min) & (green >= self.green_min) & (blue <= self.blue_max)
        ys, xs_arr = np.where(mask)
        ys = ys.tolist()
        xs_arr = xs_arr.tolist()

        if not xs_arr:
            return []

        confidence = min(1.0, len(xs_arr) / 25.0)
        if confidence < self.confidence_threshold:
            return []

        return [
            Detection(
                frame_id=sample.frame_id,
                timestamp=sample.timestamp,
                x=sum(xs_arr) / len(xs_arr),
                y=sum(ys) / len(ys),
                confidence=confidence,
                bbox_x=float(min(xs_arr)),
                bbox_y=float(min(ys)),
                bbox_w=float(max(xs_arr) - min(xs_arr) + 1),
                bbox_h=float(max(ys) - min(ys) + 1),
                source="color_threshold",
            )
        ]

    def _detect_from_ppm(self, sample: FrameSample) -> list[Detection]:
        width, _height, pixels = load_ppm_pixels(Path(sample.image_path))
        xs: list[int] = []
        ys: list[int] = []

        for index, (red, green, blue) in enumerate(pixels):
            if red >= self.red_min and green >= self.green_min and blue <= self.blue_max:
                xs.append(index % width)
                ys.append(index // width)

        if not xs:
            return []

        confidence = min(1.0, len(xs) / 25.0)
        if confidence < self.confidence_threshold:
            return []

        return [
            Detection(
                frame_id=sample.frame_id,
                timestamp=sample.timestamp,
                x=sum(xs) / len(xs),
                y=sum(ys) / len(ys),
                confidence=confidence,
                bbox_x=float(min(xs)),
                bbox_y=float(min(ys)),
                bbox_w=float(max(xs) - min(xs) + 1),
                bbox_h=float(max(ys) - min(ys) + 1),
                source="color_threshold",
            )
        ]


class ExternalDetectionsBallDetector(BallDetector):
    def __init__(self, detections_path: Path, confidence_threshold: float) -> None:
        self.detections = load_detection_map(detections_path)
        self.confidence_threshold = confidence_threshold

    def detect_all(self, sample: FrameSample) -> list[Detection]:
        payload = self.detections.get(sample.frame_id)
        if payload is None:
            return []

        raw_detections = payload.get("detections")
        if raw_detections is None:
            single = payload.get("detection")
            raw_detections = [] if not single else [single]

        results: list[Detection] = []
        for detection_payload in raw_detections:
            confidence = float(detection_payload.get("confidence", 0.0))
            if confidence < self.confidence_threshold:
                continue

            results.append(
                Detection(
                    frame_id=sample.frame_id,
                    timestamp=sample.timestamp,
                    x=float(detection_payload["x"]),
                    y=float(detection_payload["y"]),
                    confidence=confidence,
                    bbox_x=float(detection_payload.get("bbox_x", detection_payload["x"])),
                    bbox_y=float(detection_payload.get("bbox_y", detection_payload["y"])),
                    bbox_w=float(detection_payload.get("bbox_w", 0.0)),
                    bbox_h=float(detection_payload.get("bbox_h", 0.0)),
                    source=str(detection_payload.get("source", "external_detections")),
                )
            )
        return results


@dataclass
class DetectorSpec:
    kind: str
    confidence_threshold: float
    red_min: int = 220
    green_min: int = 180
    blue_max: int = 120
    detections_path: Path | None = None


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
    if spec.kind == "external_detections":
        if spec.detections_path is None:
            raise ValueError("external_detections detector requires detections_path.")
        return ExternalDetectionsBallDetector(
            detections_path=spec.detections_path,
            confidence_threshold=spec.confidence_threshold,
        )
    raise ValueError(f"Unsupported detector type: {spec.kind}")
