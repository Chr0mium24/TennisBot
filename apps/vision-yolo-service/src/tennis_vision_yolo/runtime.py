from __future__ import annotations

import asyncio
import math
import time
import uuid
from dataclasses import dataclass, field

from fastapi import WebSocket

from .models import (
    CameraSourceRequest,
    Detection,
    DetectionBox,
    DetectionCenter,
    DetectionFrame,
    VideoSourceRequest,
    VisionBackendStatus,
    VisionConfig,
    VisionStreamDetectionMessage,
    VisionStreamStatusMessage,
)


IMAGE_WIDTH = 3840
IMAGE_HEIGHT = 2160
FIXTURE_FPS = 30.0


@dataclass
class VisionRuntime:
    config: VisionConfig = field(default_factory=VisionConfig)
    run_id: str = field(default_factory=lambda: f"fixture-{uuid.uuid4().hex[:10]}")
    source: str | None = "fixture"
    source_mode: str = "idle"
    started_at: float | None = None
    frame_id: int = 0
    last_latency_ms: float | None = None
    _task: asyncio.Task[None] | None = None
    _clients: set[WebSocket] = field(default_factory=set)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def status(self) -> VisionBackendStatus:
        running = self._task is not None and not self._task.done()
        return VisionBackendStatus(
            ok=True,
            mode=self.source_mode if running else "idle",
            modelName="fixture-yolo",
            modelVersion="0.1.0",
            source=self.source,
            fps=FIXTURE_FPS if running else None,
            latencyMs=self.last_latency_ms,
            message=(
                "fixture detection stream running"
                if running
                else "ready; POST /vision/start to emit fixture detections"
            ),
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
            if self._task is None or self._task.done():
                self.run_id = f"fixture-{uuid.uuid4().hex[:10]}"
                self.started_at = time.perf_counter()
                self.frame_id = 0
                if self.source_mode == "idle":
                    self.source_mode = "video"
                    self.source = "fixture"
                self._task = asyncio.create_task(self._run_fixture_stream())
        await self.broadcast_status()
        return self.status()

    async def stop(self) -> VisionBackendStatus:
        async with self._lock:
            task = self._task
            self._task = None
            self.started_at = None
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        await self.broadcast_status()
        return self.status()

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

    async def _run_fixture_stream(self) -> None:
        interval = 1.0 / FIXTURE_FPS
        try:
            while True:
                loop_started = time.perf_counter()
                timestamp = 0.0 if self.started_at is None else loop_started - self.started_at
                for camera_id in ("wide", "tele"):
                    frame = self._fixture_frame(camera_id, self.frame_id, timestamp)
                    await self._broadcast_detection(frame)
                self.last_latency_ms = round((time.perf_counter() - loop_started) * 1000.0, 3)
                self.frame_id += 1
                await asyncio.sleep(max(0.001, interval - (time.perf_counter() - loop_started)))
        except asyncio.CancelledError:
            raise

    def _fixture_frame(self, camera_id: str, frame_id: int, timestamp: float) -> DetectionFrame:
        phase = frame_id / 32.0
        camera_offset = -26 if camera_id == "wide" else 26
        x = IMAGE_WIDTH * (0.5 + 0.22 * math.sin(phase)) + camera_offset
        y = IMAGE_HEIGHT * (0.43 + 0.10 * math.cos(phase * 0.8))
        box_size = 34 + 8 * math.sin(phase * 1.7)
        confidence = max(
            self.config.yolo.confidenceThreshold,
            min(0.99, 0.91 + 0.04 * math.sin(phase * 0.5)),
        )

        detections: list[Detection] = []
        if self.config.yolo.enabled and confidence >= self.config.yolo.confidenceThreshold:
            detections.append(
                Detection(
                    classId=0,
                    label=self.config.yolo.targetClass,
                    confidence=round(confidence, 4),
                    bbox=DetectionBox(
                        x=round(x - box_size / 2, 3),
                        y=round(y - box_size / 2, 3),
                        width=round(box_size, 3),
                        height=round(box_size, 3),
                    ),
                    center=DetectionCenter(x=round(x, 3), y=round(y, 3)),
                )
            )

        return DetectionFrame(
            runId=self.run_id,
            cameraId=camera_id,
            frameId=frame_id,
            timestampSec=round(timestamp, 6),
            imageWidth=IMAGE_WIDTH,
            imageHeight=IMAGE_HEIGHT,
            modelName="fixture-yolo",
            modelVersion="0.1.0",
            latencyMs=self.last_latency_ms or 0.0,
            detections=detections[: self.config.yolo.maxDetections],
        )
