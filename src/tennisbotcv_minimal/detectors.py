from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

from tennisbotcv_minimal.io_utils import load_detection_map, load_ppm_pixels
from tennisbotcv_minimal.types import Detection, FrameSample


class BallDetector:
    def detect_all(self, sample: FrameSample) -> list[Detection]:
        raise NotImplementedError


def _detections_from_mask(
    mask: np.ndarray,
    sample: FrameSample,
    source: str,
    confidence_threshold: float,
    min_area_px: int,
    max_area_px: int | None,
) -> list[Detection]:
    num_labels, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    detections: list[Detection] = []

    for label_id in range(1, num_labels):
        area = int(stats[label_id, cv2.CC_STAT_AREA])
        if area < min_area_px:
            continue
        if max_area_px is not None and area > max_area_px:
            continue

        confidence = min(1.0, area / 25.0)
        if confidence < confidence_threshold:
            continue

        bbox_x = float(stats[label_id, cv2.CC_STAT_LEFT])
        bbox_y = float(stats[label_id, cv2.CC_STAT_TOP])
        bbox_w = float(stats[label_id, cv2.CC_STAT_WIDTH])
        bbox_h = float(stats[label_id, cv2.CC_STAT_HEIGHT])
        cx, cy = centroids[label_id]
        detections.append(
            Detection(
                frame_id=sample.frame_id,
                timestamp=sample.timestamp,
                x=float(cx),
                y=float(cy),
                confidence=confidence,
                bbox_x=bbox_x,
                bbox_y=bbox_y,
                bbox_w=bbox_w,
                bbox_h=bbox_h,
                source=source,
            )
        )

    detections.sort(key=lambda item: item.confidence, reverse=True)
    return detections


def _apply_roi(
    mask: np.ndarray,
    x_min: int | None,
    y_min: int | None,
    x_max: int | None,
    y_max: int | None,
) -> np.ndarray:
    if x_min is None and y_min is None and x_max is None and y_max is None:
        return mask

    h, w = mask.shape[:2]
    x0 = max(0, x_min if x_min is not None else 0)
    y0 = max(0, y_min if y_min is not None else 0)
    x1 = min(w, x_max if x_max is not None else w)
    y1 = min(h, y_max if y_max is not None else h)

    roi_mask = np.zeros_like(mask)
    if x0 < x1 and y0 < y1:
        roi_mask[y0:y1, x0:x1] = mask[y0:y1, x0:x1]
    return roi_mask


def _odd_kernel_size(value: int) -> int:
    value = max(1, int(value))
    return value if value % 2 == 1 else value + 1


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
        roi_x_min: int | None = None,
        roi_y_min: int | None = None,
        roi_x_max: int | None = None,
        roi_y_max: int | None = None,
    ) -> None:
        self.confidence_threshold = confidence_threshold
        self.red_min = red_min
        self.green_min = green_min
        self.blue_max = blue_max
        self.min_area_px = 1
        self.max_area_px: int | None = None
        self.roi_x_min = roi_x_min
        self.roi_y_min = roi_y_min
        self.roi_x_max = roi_x_max
        self.roi_y_max = roi_y_max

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
        mask = _apply_roi(mask, self.roi_x_min, self.roi_y_min, self.roi_x_max, self.roi_y_max)
        return _detections_from_mask(
            mask,
            sample,
            "color_threshold",
            self.confidence_threshold,
            self.min_area_px,
            self.max_area_px,
        )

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


class HsvThresholdBallDetector(BallDetector):
    def __init__(
        self,
        confidence_threshold: float,
        hue_min: int,
        hue_max: int,
        saturation_min: int,
        value_min: int,
        min_area_px: int,
        max_area_px: int | None,
        roi_x_min: int | None,
        roi_y_min: int | None,
        roi_x_max: int | None,
        roi_y_max: int | None,
    ) -> None:
        self.confidence_threshold = confidence_threshold
        self.hue_min = hue_min
        self.hue_max = hue_max
        self.saturation_min = saturation_min
        self.value_min = value_min
        self.min_area_px = min_area_px
        self.max_area_px = max_area_px
        self.roi_x_min = roi_x_min
        self.roi_y_min = roi_y_min
        self.roi_x_max = roi_x_max
        self.roi_y_max = roi_y_max

    def detect_all(self, sample: FrameSample) -> list[Detection]:
        if sample.pixels is None:
            return []

        hsv = cv2.cvtColor(sample.pixels, cv2.COLOR_BGR2HSV)
        lower = np.array([self.hue_min, self.saturation_min, self.value_min], dtype=np.uint8)
        upper = np.array([self.hue_max, 255, 255], dtype=np.uint8)
        mask = cv2.inRange(hsv, lower, upper)
        mask = _apply_roi(mask, self.roi_x_min, self.roi_y_min, self.roi_x_max, self.roi_y_max)
        return _detections_from_mask(
            mask,
            sample,
            "hsv_threshold",
            self.confidence_threshold,
            self.min_area_px,
            self.max_area_px,
        )


class MotionHsvBallDetector(BallDetector):
    def __init__(
        self,
        confidence_threshold: float,
        hue_min: int,
        hue_max: int,
        saturation_min: int,
        value_min: int,
        motion_threshold: int,
        motion_blur_kernel: int,
        min_area_px: int,
        max_area_px: int | None,
        min_box_size_px: int,
        max_box_size_px: int,
        max_aspect_ratio: float,
        roi_padding_px: int,
        temporal_max_distance_px: float,
        temporal_score_weight: float,
        roi_x_min: int | None,
        roi_y_min: int | None,
        roi_x_max: int | None,
        roi_y_max: int | None,
    ) -> None:
        self.confidence_threshold = confidence_threshold
        self.hue_min = hue_min
        self.hue_max = hue_max
        self.saturation_min = saturation_min
        self.value_min = value_min
        self.motion_threshold = motion_threshold
        self.motion_blur_kernel = _odd_kernel_size(motion_blur_kernel)
        self.min_area_px = min_area_px
        self.max_area_px = max_area_px
        self.min_box_size_px = min_box_size_px
        self.max_box_size_px = max_box_size_px
        self.max_aspect_ratio = max_aspect_ratio
        self.roi_padding_px = roi_padding_px
        self.temporal_max_distance_px = temporal_max_distance_px
        self.temporal_score_weight = temporal_score_weight
        self.roi_x_min = roi_x_min
        self.roi_y_min = roi_y_min
        self.roi_x_max = roi_x_max
        self.roi_y_max = roi_y_max
        self.previous_gray: np.ndarray | None = None
        self.previous_detection: Detection | None = None

    def detect_all(self, sample: FrameSample) -> list[Detection]:
        if sample.pixels is None:
            return []

        gray = cv2.cvtColor(sample.pixels, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (self.motion_blur_kernel, self.motion_blur_kernel), 0)
        if self.previous_gray is None:
            self.previous_gray = gray
            return []

        frame_delta = gray.astype(np.int16) - self.previous_gray.astype(np.int16)
        self.previous_gray = gray
        motion_mask = (frame_delta >= self.motion_threshold).astype(np.uint8) * 255
        motion_mask = cv2.morphologyEx(motion_mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        motion_mask = _apply_roi(
            motion_mask,
            self.roi_x_min,
            self.roi_y_min,
            self.roi_x_max,
            self.roi_y_max,
        )

        detections = self._detections_from_motion_mask(motion_mask, sample)
        detections.sort(key=lambda item: item.confidence, reverse=True)
        if detections:
            self.previous_detection = detections[0]
        return detections

    def _detections_from_motion_mask(self, motion_mask: np.ndarray, sample: FrameSample) -> list[Detection]:
        num_labels, _labels, stats, centroids = cv2.connectedComponentsWithStats(
            motion_mask.astype(np.uint8),
            8,
        )
        detections: list[Detection] = []

        for label_id in range(1, num_labels):
            area = int(stats[label_id, cv2.CC_STAT_AREA])
            if not self._valid_area(area):
                continue

            x = int(stats[label_id, cv2.CC_STAT_LEFT])
            y = int(stats[label_id, cv2.CC_STAT_TOP])
            w = int(stats[label_id, cv2.CC_STAT_WIDTH])
            h = int(stats[label_id, cv2.CC_STAT_HEIGHT])
            if not self._valid_shape(w, h):
                continue

            detection = self._best_hsv_blob_in_motion_roi(sample, motion_mask, area, x, y, w, h)
            if detection is not None:
                detections.append(detection)

        return detections

    def _best_hsv_blob_in_motion_roi(
        self,
        sample: FrameSample,
        motion_mask: np.ndarray,
        motion_area: int,
        x: int,
        y: int,
        w: int,
        h: int,
    ) -> Detection | None:
        frame = sample.pixels
        if frame is None:
            return None

        frame_h, frame_w = frame.shape[:2]
        x0 = max(0, x - self.roi_padding_px)
        y0 = max(0, y - self.roi_padding_px)
        x1 = min(frame_w, x + w + self.roi_padding_px)
        y1 = min(frame_h, y + h + self.roi_padding_px)
        if x0 >= x1 or y0 >= y1:
            return None

        crop = frame[y0:y1, x0:x1]
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        lower = np.array([self.hue_min, self.saturation_min, self.value_min], dtype=np.uint8)
        upper = np.array([self.hue_max, 255, 255], dtype=np.uint8)
        hsv_mask = cv2.inRange(hsv, lower, upper)
        local_motion_mask = motion_mask[y0:y1, x0:x1]
        hsv_mask = cv2.morphologyEx(hsv_mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))

        num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(hsv_mask, 8)
        best_detection: Detection | None = None
        best_confidence = 0.0

        for label_id in range(1, num_labels):
            blob_area = int(stats[label_id, cv2.CC_STAT_AREA])
            if not self._valid_area(blob_area):
                continue

            bx = int(stats[label_id, cv2.CC_STAT_LEFT])
            by = int(stats[label_id, cv2.CC_STAT_TOP])
            bw = int(stats[label_id, cv2.CC_STAT_WIDTH])
            bh = int(stats[label_id, cv2.CC_STAT_HEIGHT])
            if not self._valid_shape(bw, bh):
                continue

            blob_mask = labels == label_id
            motion_overlap = int(np.count_nonzero(local_motion_mask[blob_mask]))
            if motion_overlap == 0:
                continue

            local_cx, local_cy = centroids[label_id]
            cx = x0 + float(local_cx)
            cy = y0 + float(local_cy)
            confidence = self._score_candidate(
                crop,
                motion_area,
                blob_area,
                bx,
                by,
                bw,
                bh,
                cx,
                cy,
            )
            if confidence < self.confidence_threshold or confidence <= best_confidence:
                continue

            best_confidence = confidence
            best_detection = Detection(
                frame_id=sample.frame_id,
                timestamp=sample.timestamp,
                x=cx,
                y=cy,
                confidence=confidence,
                bbox_x=float(x0 + bx),
                bbox_y=float(y0 + by),
                bbox_w=float(bw),
                bbox_h=float(bh),
                source="motion_hsv",
            )

        return best_detection

    def _valid_area(self, area: int) -> bool:
        if area < self.min_area_px:
            return False
        if self.max_area_px is not None and area > self.max_area_px:
            return False
        return True

    def _valid_shape(self, w: int, h: int) -> bool:
        if w < self.min_box_size_px or h < self.min_box_size_px:
            return False
        if w > self.max_box_size_px or h > self.max_box_size_px:
            return False
        aspect_ratio = max(w / max(h, 1), h / max(w, 1))
        return aspect_ratio <= self.max_aspect_ratio

    def _score_candidate(
        self,
        frame: np.ndarray,
        motion_area: int,
        blob_area: int,
        x: int,
        y: int,
        w: int,
        h: int,
        cx: float,
        cy: float,
    ) -> float:
        motion_score = min(1.0, motion_area / max(float(self.max_area_px or 25), 1.0))
        area_score = min(1.0, blob_area / 25.0)
        color_score = self._local_color_score(frame, x, y, w, h)
        shape_score = self._shape_score(w, h)
        temporal_score = self._temporal_score(cx, cy)
        base_score = 0.20 * motion_score + 0.25 * area_score + 0.25 * color_score + 0.30 * shape_score
        confidence = base_score * (1.0 - self.temporal_score_weight) + temporal_score * self.temporal_score_weight
        return max(0.0, min(1.0, confidence))

    def _local_color_score(self, frame: np.ndarray, x: int, y: int, w: int, h: int) -> float:
        height, width = frame.shape[:2]
        x0 = max(0, x - self.roi_padding_px)
        y0 = max(0, y - self.roi_padding_px)
        x1 = min(width, x + w + self.roi_padding_px)
        y1 = min(height, y + h + self.roi_padding_px)
        if x0 >= x1 or y0 >= y1:
            return 0.0

        crop = frame[y0:y1, x0:x1]
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        lower = np.array([self.hue_min, self.saturation_min, self.value_min], dtype=np.uint8)
        upper = np.array([self.hue_max, 255, 255], dtype=np.uint8)
        hsv_mask = cv2.inRange(hsv, lower, upper)
        hsv_ratio = float(np.count_nonzero(hsv_mask)) / max(float(hsv_mask.size), 1.0)
        value_mean = float(hsv[:, :, 2].mean()) / 255.0
        return max(hsv_ratio, value_mean * 0.65)

    def _shape_score(self, w: int, h: int) -> float:
        aspect_ratio = max(w / max(h, 1), h / max(w, 1))
        aspect_score = max(0.0, 1.0 - (aspect_ratio - 1.0) / max(self.max_aspect_ratio - 1.0, 1e-6))
        size = max(w, h)
        size_score = max(0.0, 1.0 - abs(size - 10.0) / max(self.max_box_size_px, 1))
        return 0.65 * aspect_score + 0.35 * size_score

    def _temporal_score(self, x: float, y: float) -> float:
        if self.previous_detection is None:
            return 0.5
        distance = float(np.hypot(x - self.previous_detection.x, y - self.previous_detection.y))
        if distance > self.temporal_max_distance_px:
            return 0.0
        return 1.0 - distance / max(self.temporal_max_distance_px, 1.0)


class YoloBallDetector(BallDetector):
    def __init__(
        self,
        confidence_threshold: float,
        model_path: str,
        class_names: Sequence[str],
        class_ids: Sequence[int],
        imgsz: int | None,
        device: str | None,
        roi_x_min: int | None,
        roi_y_min: int | None,
        roi_x_max: int | None,
        roi_y_max: int | None,
    ) -> None:
        try:
            from ultralytics import YOLO
        except ImportError as exc:  # pragma: no cover - depends on optional package.
            raise RuntimeError(
                "YOLO detector requires ultralytics. Install it with `uv add ultralytics`."
            ) from exc

        self.model = YOLO(model_path)
        self.confidence_threshold = confidence_threshold
        self.class_names = {name.lower().replace("_", " ") for name in class_names}
        self.class_ids = set(class_ids)
        self.imgsz = imgsz
        self.device = device
        self.roi_x_min = roi_x_min
        self.roi_y_min = roi_y_min
        self.roi_x_max = roi_x_max
        self.roi_y_max = roi_y_max

    def detect_all(self, sample: FrameSample) -> list[Detection]:
        if sample.pixels is None:
            return []

        predict_kwargs = {
            "source": sample.pixels,
            "conf": self.confidence_threshold,
            "verbose": False,
        }
        if self.imgsz is not None:
            predict_kwargs["imgsz"] = self.imgsz
        if self.device:
            predict_kwargs["device"] = self.device

        results = self.model.predict(**predict_kwargs)
        if not results:
            return []

        names = getattr(results[0], "names", {}) or {}
        detections: list[Detection] = []
        boxes = getattr(results[0], "boxes", None)
        if boxes is None:
            return []

        for box in boxes:
            confidence = float(box.conf[0])
            if confidence < self.confidence_threshold:
                continue

            class_id = int(box.cls[0]) if box.cls is not None else -1
            class_name = str(names.get(class_id, "")).lower().replace("_", " ")
            if not self._accept_class(class_id, class_name):
                continue

            x1, y1, x2, y2 = [float(value) for value in box.xyxy[0]]
            cx = (x1 + x2) / 2.0
            cy = (y1 + y2) / 2.0
            if not self._inside_roi(cx, cy):
                continue

            detections.append(
                Detection(
                    frame_id=sample.frame_id,
                    timestamp=sample.timestamp,
                    x=cx,
                    y=cy,
                    confidence=confidence,
                    bbox_x=x1,
                    bbox_y=y1,
                    bbox_w=x2 - x1,
                    bbox_h=y2 - y1,
                    source=f"yolo:{class_name or class_id}",
                )
            )

        detections.sort(key=lambda item: item.confidence, reverse=True)
        return detections

    def _accept_class(self, class_id: int, class_name: str) -> bool:
        if not self.class_ids and not self.class_names:
            return True
        if class_id in self.class_ids:
            return True
        return class_name in self.class_names

    def _inside_roi(self, x: float, y: float) -> bool:
        if self.roi_x_min is not None and x < self.roi_x_min:
            return False
        if self.roi_y_min is not None and y < self.roi_y_min:
            return False
        if self.roi_x_max is not None and x > self.roi_x_max:
            return False
        if self.roi_y_max is not None and y > self.roi_y_max:
            return False
        return True


@dataclass
class DetectorSpec:
    kind: str
    confidence_threshold: float
    red_min: int = 220
    green_min: int = 180
    blue_max: int = 120
    hue_min: int = 25
    hue_max: int = 45
    saturation_min: int = 70
    value_min: int = 150
    min_area_px: int = 1
    max_area_px: int | None = None
    roi_x_min: int | None = None
    roi_y_min: int | None = None
    roi_x_max: int | None = None
    roi_y_max: int | None = None
    detections_path: Path | None = None
    yolo_model_path: str = "yolov8n.pt"
    yolo_class_names: tuple[str, ...] = ("sports ball", "tennis ball", "ball")
    yolo_class_ids: tuple[int, ...] = ()
    yolo_imgsz: int | None = None
    yolo_device: str | None = None
    motion_threshold: int = 12
    motion_blur_kernel: int = 5
    min_box_size_px: int = 2
    max_box_size_px: int = 40
    max_aspect_ratio: float = 3.0
    roi_padding_px: int = 20
    temporal_max_distance_px: float = 160.0
    temporal_score_weight: float = 0.35


def build_detector(spec: DetectorSpec) -> BallDetector:
    if spec.kind == "ground_truth":
        return GroundTruthBallDetector(spec.confidence_threshold)
    if spec.kind == "color_threshold":
        return ColorThresholdBallDetector(
            confidence_threshold=spec.confidence_threshold,
            red_min=spec.red_min,
            green_min=spec.green_min,
            blue_max=spec.blue_max,
            roi_x_min=spec.roi_x_min,
            roi_y_min=spec.roi_y_min,
            roi_x_max=spec.roi_x_max,
            roi_y_max=spec.roi_y_max,
        )
    if spec.kind == "external_detections":
        if spec.detections_path is None:
            raise ValueError("external_detections detector requires detections_path.")
        return ExternalDetectionsBallDetector(
            detections_path=spec.detections_path,
            confidence_threshold=spec.confidence_threshold,
        )
    if spec.kind == "hsv_threshold":
        return HsvThresholdBallDetector(
            confidence_threshold=spec.confidence_threshold,
            hue_min=spec.hue_min,
            hue_max=spec.hue_max,
            saturation_min=spec.saturation_min,
            value_min=spec.value_min,
            min_area_px=spec.min_area_px,
            max_area_px=spec.max_area_px,
            roi_x_min=spec.roi_x_min,
            roi_y_min=spec.roi_y_min,
            roi_x_max=spec.roi_x_max,
            roi_y_max=spec.roi_y_max,
        )
    if spec.kind == "motion_hsv":
        return MotionHsvBallDetector(
            confidence_threshold=spec.confidence_threshold,
            hue_min=spec.hue_min,
            hue_max=spec.hue_max,
            saturation_min=spec.saturation_min,
            value_min=spec.value_min,
            motion_threshold=spec.motion_threshold,
            motion_blur_kernel=spec.motion_blur_kernel,
            min_area_px=spec.min_area_px,
            max_area_px=spec.max_area_px,
            min_box_size_px=spec.min_box_size_px,
            max_box_size_px=spec.max_box_size_px,
            max_aspect_ratio=spec.max_aspect_ratio,
            roi_padding_px=spec.roi_padding_px,
            temporal_max_distance_px=spec.temporal_max_distance_px,
            temporal_score_weight=spec.temporal_score_weight,
            roi_x_min=spec.roi_x_min,
            roi_y_min=spec.roi_y_min,
            roi_x_max=spec.roi_x_max,
            roi_y_max=spec.roi_y_max,
        )
    if spec.kind == "yolo":
        return YoloBallDetector(
            confidence_threshold=spec.confidence_threshold,
            model_path=spec.yolo_model_path,
            class_names=spec.yolo_class_names,
            class_ids=spec.yolo_class_ids,
            imgsz=spec.yolo_imgsz,
            device=spec.yolo_device,
            roi_x_min=spec.roi_x_min,
            roi_y_min=spec.roi_y_min,
            roi_x_max=spec.roi_x_max,
            roi_y_max=spec.roi_y_max,
        )
    raise ValueError(f"Unsupported detector type: {spec.kind}")
