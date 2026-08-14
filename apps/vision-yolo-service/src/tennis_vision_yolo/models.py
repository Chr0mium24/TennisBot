from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class VisionBackendStatus(BaseModel):
    ok: bool
    mode: Literal["idle", "video", "camera"]
    modelName: str | None = None
    modelVersion: str | None = None
    source: str | None = None
    fps: float | None = None
    latencyMs: float | None = None
    message: str


class DetectionBox(BaseModel):
    x: float
    y: float
    width: float
    height: float


class DetectionCenter(BaseModel):
    x: float
    y: float


class Detection(BaseModel):
    classId: int
    label: str
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: DetectionBox
    center: DetectionCenter


class DetectionFrame(BaseModel):
    runId: str
    cameraId: str
    frameId: int
    timestampSec: float
    imageWidth: int
    imageHeight: int
    modelName: str
    modelVersion: str
    latencyMs: float
    detections: list[Detection]


class YoloConfig(BaseModel):
    enabled: bool = True
    confidenceThreshold: float = Field(default=0.35, ge=0.0, le=1.0)
    iouThreshold: float = Field(default=0.5, ge=0.0, le=1.0)
    maxDetections: int = Field(default=8, ge=1, le=100)
    targetClass: str = "tennis_ball"


class VisionConfig(BaseModel):
    yolo: YoloConfig = Field(default_factory=YoloConfig)


class VideoSourceRequest(BaseModel):
    leftPath: str
    rightPath: str
    fps: float | None = Field(default=None, gt=0)


class CameraSourceRequest(BaseModel):
    wideDevice: str = "/dev/video0"
    teleDevice: str = "/dev/video1"
    fps: float | None = Field(default=None, gt=0)


class VisionFrameRequest(BaseModel):
    cameraId: str
    frameId: int
    timestampSec: float
    imageWidth: int = Field(gt=0)
    imageHeight: int = Field(gt=0)
    imageDataUrl: str


class VisionStreamStatusMessage(BaseModel):
    type: Literal["status"] = "status"
    status: VisionBackendStatus


class VisionStreamDetectionMessage(BaseModel):
    type: Literal["detection"] = "detection"
    frame: DetectionFrame


class VisionStreamErrorMessage(BaseModel):
    type: Literal["error"] = "error"
    message: str


VisionStreamMessage = (
    VisionStreamStatusMessage | VisionStreamDetectionMessage | VisionStreamErrorMessage
)
