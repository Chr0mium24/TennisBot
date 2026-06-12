from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field

from fastapi import WebSocket

from .models import (
    CameraSourceRequest,
    DetectionFrame,
    VisionFrameRequest,
    VideoSourceRequest,
    VisionBackendStatus,
    VisionConfig,
    VisionStreamDetectionMessage,
    VisionStreamStatusMessage,
)
from .detector import YoloFrameDetector


@dataclass
class VisionRuntime:
    config: VisionConfig = field(default_factory=VisionConfig)
    run_id: str = field(default_factory=lambda: f"stream-{uuid.uuid4().hex[:10]}")
    source: str | None = None
    source_mode: str = "idle"
    started_at: float | None = None
    last_latency_ms: float | None = None
    _clients: set[WebSocket] = field(default_factory=set)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _detector: YoloFrameDetector = field(default_factory=YoloFrameDetector)
    _running: bool = False

    def status(self) -> VisionBackendStatus:
        detector_state = self._detector.state
        running = self._running
        ok = detector_state.ready if running else True
        model_name = detector_state.model_name if detector_state.ready else None
        model_version = detector_state.model_version if detector_state.ready else None
        if not self.source:
            message = "等待图像输入：请在真实视频模式下选择视频并开启 YOLO 推理。"
        elif running:
            message = detector_state.message if not detector_state.ready else "等待前端上传当前视频帧。"
        else:
            message = "ready; POST /vision/start 后接收前端上传的视频帧。"

        return VisionBackendStatus(
            ok=ok,
            mode=self.source_mode if running and self.source_mode != "idle" else "idle",
            modelName=model_name,
            modelVersion=model_version,
            source=self.source,
            fps=None,
            latencyMs=self.last_latency_ms,
            message=message,
        )

    async def update_config(self, config: VisionConfig) -> VisionConfig:
        self.config = config
        await self.broadcast_status()
        return self.config

    async def set_video_source(self, source: VideoSourceRequest) -> VisionBackendStatus:
        self.source = f"video:{source.leftPath}::{source.rightPath}"
        self.source_mode = "video"
        await self.broadcast_status()
        return self.status()

    async def set_camera_source(self, source: CameraSourceRequest) -> VisionBackendStatus:
        self.source = f"camera:{source.wideDevice}::{source.teleDevice}"
        self.source_mode = "camera"
        await self.broadcast_status()
        return self.status()

    async def start(self) -> VisionBackendStatus:
        async with self._lock:
            if not self._running:
                self.run_id = f"stream-{uuid.uuid4().hex[:10]}"
                self.started_at = time.perf_counter()
                self._running = True
        await self.broadcast_status()
        return self.status()

    async def stop(self) -> VisionBackendStatus:
        async with self._lock:
            self._running = False
            self.started_at = None
        await self.broadcast_status()
        return self.status()

    async def handle_frame(self, frame: VisionFrameRequest) -> DetectionFrame:
        if self.source_mode == "idle":
            self.source_mode = "video"
        if not self.source:
            self.source = "frontend-frame"
        started = time.perf_counter()
        detections = self._detector.detect_data_url(frame.imageDataUrl, self.config.yolo)
        self.last_latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
        detection_frame = DetectionFrame(
            runId=self.run_id,
            cameraId=frame.cameraId,
            frameId=frame.frameId,
            timestampSec=frame.timestampSec,
            imageWidth=frame.imageWidth,
            imageHeight=frame.imageHeight,
            modelName=self._detector.state.model_name or "no-yolo-model",
            modelVersion=self._detector.state.model_version or "not-loaded",
            latencyMs=self.last_latency_ms,
            detections=detections[: self.config.yolo.maxDetections],
        )
        await self._broadcast_detection(detection_frame)
        return detection_frame

    async def add_client(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._clients.add(websocket)
        await websocket.send_json(VisionStreamStatusMessage(status=self.status()).model_dump())

    def remove_client(self, websocket: WebSocket) -> None:
        self._clients.discard(websocket)

    async def broadcast_status(self) -> None:
        await self._broadcast(VisionStreamStatusMessage(status=self.status()).model_dump())

    async def _broadcast_detection(self, frame: DetectionFrame) -> None:
        await self._broadcast(VisionStreamDetectionMessage(frame=frame).model_dump())

    async def _broadcast(self, payload: dict) -> None:
        disconnected: list[WebSocket] = []
        for client in list(self._clients):
            try:
                await client.send_json(payload)
            except Exception:
                disconnected.append(client)
        for client in disconnected:
            self.remove_client(client)
