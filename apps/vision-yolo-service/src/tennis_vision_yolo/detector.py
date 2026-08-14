from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from io import BytesIO
from typing import Any

from .models import Detection, DetectionBox, DetectionCenter, YoloConfig


@dataclass
class DetectorState:
    ready: bool
    model_name: str | None
    model_version: str | None
    message: str


class YoloFrameDetector:
    def __init__(self) -> None:
        self._model_path = os.environ.get("TENNIS_YOLO_MODEL")
        self._model: Any | None = None
        self._names: dict[int, str] = {}
        self.state = self._load_state()

    def detect_data_url(self, image_data_url: str, config: YoloConfig) -> list[Detection]:
        if not config.enabled or not self._model:
            return []

        image = self._decode_image(image_data_url)
        result = self._model.predict(
            image,
            conf=config.confidenceThreshold,
            iou=config.iouThreshold,
            max_det=config.maxDetections,
            verbose=False,
        )[0]

        detections: list[Detection] = []
        for box in result.boxes:
            class_id = int(box.cls.item())
            label = self._names.get(class_id, str(class_id))
            if config.targetClass and label != config.targetClass:
                continue

            x1, y1, x2, y2 = [float(v) for v in box.xyxy[0].tolist()]
            confidence = float(box.conf.item())
            detections.append(
                Detection(
                    classId=class_id,
                    label=label,
                    confidence=round(confidence, 4),
                    bbox=DetectionBox(
                        x=round(x1, 3),
                        y=round(y1, 3),
                        width=round(x2 - x1, 3),
                        height=round(y2 - y1, 3),
                    ),
                    center=DetectionCenter(
                        x=round((x1 + x2) * 0.5, 3),
                        y=round((y1 + y2) * 0.5, 3),
                    ),
                )
            )

        return detections

    def _load_state(self) -> DetectorState:
        if not self._model_path:
            return DetectorState(
                ready=False,
                model_name=None,
                model_version=None,
                message="未设置 TENNIS_YOLO_MODEL，服务只接收帧但不执行 YOLO 推理。",
            )

        try:
            from ultralytics import YOLO
        except Exception as exc:
            return DetectorState(
                ready=False,
                model_name=None,
                model_version=None,
                message=f"未安装 YOLO runtime，请运行 uv sync --extra yolo ({exc})。",
            )

        self._model = YOLO(self._model_path)
        names = getattr(self._model, "names", {})
        self._names = {int(k): str(v) for k, v in dict(names).items()}
        return DetectorState(
            ready=True,
            model_name=os.path.basename(self._model_path),
            model_version="ultralytics",
            message="YOLO 模型已加载，等待前端上传当前视频帧。",
        )

    @staticmethod
    def _decode_image(image_data_url: str):
        try:
            _, encoded = image_data_url.split(",", 1)
        except ValueError:
            encoded = image_data_url

        from PIL import Image

        data = base64.b64decode(encoded)
        return Image.open(BytesIO(data)).convert("RGB")
