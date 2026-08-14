from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .models import CameraSourceRequest, VideoSourceRequest, VisionConfig, VisionFrameRequest
from .runtime import VisionRuntime


def create_app(runtime: VisionRuntime | None = None) -> FastAPI:
    vision_runtime = runtime or VisionRuntime()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            await vision_runtime.stop()

    app = FastAPI(title="Tennis Vision YOLO Service", version="0.1.0", lifespan=lifespan)
    app.state.vision_runtime = vision_runtime

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/vision/status")
    async def vision_status():
        return vision_runtime.status()

    @app.post("/vision/config")
    async def vision_config(config: VisionConfig):
        return await vision_runtime.update_config(config)

    @app.post("/vision/source/video")
    async def vision_source_video(source: VideoSourceRequest):
        return await vision_runtime.set_video_source(source)

    @app.post("/vision/source/camera")
    async def vision_source_camera(source: CameraSourceRequest):
        return await vision_runtime.set_camera_source(source)

    @app.post("/vision/start")
    async def vision_start():
        return await vision_runtime.start()

    @app.post("/vision/stop")
    async def vision_stop():
        return await vision_runtime.stop()

    @app.post("/vision/frame")
    async def vision_frame(frame: VisionFrameRequest):
        return await vision_runtime.handle_frame(frame)

    async def stream(websocket: WebSocket) -> None:
        await vision_runtime.add_client(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            vision_runtime.remove_client(websocket)

    app.websocket("/vision/stream")(stream)
    app.websocket("/vision")(stream)

    return app


app = create_app()
