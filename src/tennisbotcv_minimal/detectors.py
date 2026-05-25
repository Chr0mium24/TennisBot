from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from tennisbotcv_minimal.types import Detection, FrameSample


class BallDetector:
    def detect_all(self, sample: FrameSample) -> list[Detection]:
        raise NotImplementedError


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
        boxes = getattr(results[0], "boxes", None)
        if boxes is None:
            return []

        detections: list[Detection] = []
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
    kind: str = "yolo"
    confidence_threshold: float = 0.05
    yolo_model_path: str = "yolov8n.pt"
    yolo_class_names: tuple[str, ...] = ("sports ball", "tennis ball", "ball")
    yolo_class_ids: tuple[int, ...] = ()
    yolo_imgsz: int | None = None
    yolo_device: str | None = None
    roi_x_min: int | None = None
    roi_y_min: int | None = None
    roi_x_max: int | None = None
    roi_y_max: int | None = None


def build_detector(spec: DetectorSpec) -> BallDetector:
    if spec.kind != "yolo":
        raise ValueError(f"Unsupported detector type after cleanup: {spec.kind}")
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
