from __future__ import annotations

import logging
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from tennisbotcv_minimal.board_web.config import BOARD_CONFIG
from tennisbotcv_minimal.board_web.models import (
    CommandResponse,
    Mode,
    RecordingsResponse,
    RecordingInfo,
    StatusResponse,
)
from tennisbotcv_minimal.board_web.pipeline import PREVIEW_BOUNDARY, ProcessManager

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"

manager = ProcessManager(BOARD_CONFIG)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    BOARD_CONFIG.recording_dir.mkdir(parents=True, exist_ok=True)
    BOARD_CONFIG.snapshot_dir.mkdir(parents=True, exist_ok=True)
    yield
    manager.stop_all()


app = FastAPI(title="TennisBot Board Control", lifespan=lifespan)

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    index_path = STATIC_DIR / "index.html"
    if index_path.exists():
        return HTMLResponse(content=index_path.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>TennisBot Board Control</h1><p>No index.html found</p>")


@app.get("/api/status", response_model=StatusResponse)
async def get_status() -> StatusResponse:
    cameras = [manager.camera_status(cam) for cam in BOARD_CONFIG.cameras]
    return StatusResponse(
        mode=manager.mode,
        cameras=cameras,
        recording_session=manager.recording_session,
        recording_start_time=manager.recording_start_time,
    )


@app.post("/api/preview/start", response_model=CommandResponse)
async def preview_start() -> CommandResponse:
    try:
        manager.start_preview()
        return CommandResponse(ok=True, message="Preview started")
    except Exception as exc:
        logger.exception("Failed to start preview")
        return CommandResponse(ok=False, message=str(exc))


@app.post("/api/preview/stop", response_model=CommandResponse)
async def preview_stop() -> CommandResponse:
    try:
        manager.stop_preview()
        return CommandResponse(ok=True, message="Preview stopped")
    except Exception as exc:
        logger.exception("Failed to stop preview")
        return CommandResponse(ok=False, message=str(exc))


@app.post("/api/record/start", response_model=CommandResponse)
async def record_start(session: str | None = None) -> CommandResponse:
    try:
        result = manager.start_record(session_time=session)
        return CommandResponse(ok=True, message=f"Recording started: {result}")
    except Exception as exc:
        logger.exception("Failed to start recording")
        return CommandResponse(ok=False, message=str(exc))


@app.post("/api/record/stop", response_model=CommandResponse)
async def record_stop() -> CommandResponse:
    try:
        manager.stop_record()
        return CommandResponse(ok=True, message="Recording stopped")
    except Exception as exc:
        logger.exception("Failed to stop recording")
        return CommandResponse(ok=False, message=str(exc))


@app.get("/api/preview/{cam_name}/stream")
async def preview_stream(cam_name: str) -> StreamingResponse:
    cam = _camera_by_name(cam_name)
    if manager.mode == Mode.RECORD:
        raise HTTPException(status_code=409, detail="Stop recording before starting live preview")
    try:
        return StreamingResponse(
            manager.stream_preview(cam),
            media_type=f"multipart/x-mixed-replace; boundary={PREVIEW_BOUNDARY}",
            headers={
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/snapshot/{cam_name}")
async def snapshot(cam_name: str) -> FileResponse:
    cam = _camera_by_name(cam_name)
    try:
        path = manager.capture_snapshot(cam)
        return FileResponse(path, media_type="image/jpeg", filename=f"snapshot_{cam_name}.jpg")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/recordings", response_model=RecordingsResponse)
async def list_recordings() -> RecordingsResponse:
    rec_dir = BOARD_CONFIG.recording_dir
    if not rec_dir.exists():
        return RecordingsResponse(recordings=[])
    recordings: list[RecordingInfo] = []
    for f in sorted(rec_dir.glob("*.h264"), key=lambda p: p.stat().st_mtime, reverse=True):
        stat = f.stat()
        recordings.append(RecordingInfo(
            filename=f.name,
            size_bytes=stat.st_size,
            mtime=stat.st_mtime,
        ))
    return RecordingsResponse(recordings=recordings)


@app.get("/api/download/{filename}")
async def download(filename: str) -> FileResponse:
    return _serve_raw(filename)


@app.get("/api/convert/{filename}")
async def convert(filename: str) -> StreamingResponse:
    file_path = _resolve_file(filename)
    return StreamingResponse(
        _stream_ffmpeg_convert(file_path),
        media_type="video/mp4",
        headers={"Content-Disposition": f'attachment; filename="{filename.rsplit(".", 1)[0]}.mp4"'},
    )


def _resolve_file(filename: str) -> Path:
    file_path = BOARD_CONFIG.recording_dir / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    real_path = file_path.resolve()
    real_rec_dir = BOARD_CONFIG.recording_dir.resolve()
    if not str(real_path).startswith(str(real_rec_dir)):
        raise HTTPException(status_code=403, detail="Access denied")
    return real_path


def _serve_raw(filename: str) -> FileResponse:
    return FileResponse(
        path=str(_resolve_file(filename)),
        media_type="application/octet-stream",
        filename=filename,
    )


def _camera_by_name(cam_name: str):
    for cam in BOARD_CONFIG.cameras:
        if cam.name == cam_name:
            return cam
    raise HTTPException(status_code=404, detail=f"Camera not found: {cam_name}")


def _stream_ffmpeg_convert(src: Path) -> AsyncGenerator[bytes, None]:
    proc = subprocess.Popen(
        ["ffmpeg", "-i", str(src), "-c", "copy", "-f", "mp4", "-movflags", "frag_keyframe+empty_moov", "-y", "pipe:1"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        while True:
            chunk = proc.stdout.read(65536)
            if not chunk:
                break
            yield chunk
    finally:
        proc.stdout.close()
        proc.wait()


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    uvicorn.run(
        "tennisbotcv_minimal.board_web.app:app",
        host=BOARD_CONFIG.host,
        port=BOARD_CONFIG.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
