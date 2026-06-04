from __future__ import annotations

import logging
import subprocess
import tempfile
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import AsyncGenerator
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

try:
    from board.backend.config import BOARD_CONFIG
    from board.backend.models import (
        CalibrationImagesResponse,
        CalibrationImageSample,
        CalibrationPairSample,
        CalibrationSaveResponse,
        CalibrationStatusResponse,
        CommandResponse,
        FileBatchRequest,
        Mode,
        RecordingsResponse,
        RecordingInfo,
        ServiceActionRequest,
        ServiceActionResponse,
        ServiceLogsResponse,
        ServicesStatusResponse,
        StatusResponse,
        TrackingStatusResponse,
        TrackingUploadResponse,
    )
    from board.backend.pipeline import PREVIEW_BOUNDARY, ProcessManager
    from board.backend.services import BoardServiceController, collect_board_health
except ModuleNotFoundError:
    from config import BOARD_CONFIG
    from models import (
        CalibrationImagesResponse,
        CalibrationImageSample,
        CalibrationPairSample,
        CalibrationSaveResponse,
        CalibrationStatusResponse,
        CommandResponse,
        FileBatchRequest,
        Mode,
        RecordingsResponse,
        RecordingInfo,
        ServiceActionRequest,
        ServiceActionResponse,
        ServiceLogsResponse,
        ServicesStatusResponse,
        StatusResponse,
        TrackingStatusResponse,
        TrackingUploadResponse,
    )
    from pipeline import PREVIEW_BOUNDARY, ProcessManager
    from services import BoardServiceController, collect_board_health

logger = logging.getLogger(__name__)


def _default_static_dir() -> Path:
    source_static_dir = Path(__file__).resolve().parents[1] / "static"
    if source_static_dir.is_dir():
        return source_static_dir
    return Path(__file__).resolve().parent / "static"


STATIC_DIR = _default_static_dir()

manager = ProcessManager(BOARD_CONFIG)
service_controller = BoardServiceController()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    BOARD_CONFIG.recording_dir.mkdir(parents=True, exist_ok=True)
    BOARD_CONFIG.snapshot_dir.mkdir(parents=True, exist_ok=True)
    BOARD_CONFIG.calibration_dir.mkdir(parents=True, exist_ok=True)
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


@app.get("/record", response_class=HTMLResponse)
async def record() -> HTMLResponse:
    record_path = STATIC_DIR / "record.html"
    if record_path.exists():
        return HTMLResponse(content=record_path.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>TennisBot Record</h1><p>No record.html found</p>")


@app.get("/calibration", response_class=HTMLResponse)
async def calibration() -> HTMLResponse:
    calibration_path = STATIC_DIR / "calibration.html"
    if calibration_path.exists():
        return HTMLResponse(content=calibration_path.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>TennisBot Calibration</h1><p>No calibration.html found</p>")


@app.get("/live", response_class=HTMLResponse)
async def live_tracking() -> HTMLResponse:
    live_path = STATIC_DIR / "live.html"
    if live_path.exists():
        return HTMLResponse(content=live_path.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>TennisBot Live Tracking</h1><p>No live.html found</p>")


@app.get("/tennisweb", response_class=HTMLResponse)
async def tennisweb() -> HTMLResponse:
    tennisweb_path = STATIC_DIR / "tennisweb" / "index.html"
    if tennisweb_path.exists():
        return HTMLResponse(content=tennisweb_path.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>TennisWeb</h1><p>No TennisWeb build found</p>")


@app.get("/services", response_class=HTMLResponse)
async def services_page() -> HTMLResponse:
    services_path = STATIC_DIR / "services.html"
    if services_path.exists():
        return HTMLResponse(content=services_path.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>TennisBot Services</h1><p>No services.html found</p>")


@app.get("/api/status", response_model=StatusResponse)
async def get_status() -> StatusResponse:
    cameras = [manager.camera_status(cam) for cam in BOARD_CONFIG.cameras]
    return StatusResponse(
        mode=manager.mode,
        cameras=cameras,
        recording_session=manager.recording_session,
        recording_start_time=manager.recording_start_time,
        health=collect_board_health(BOARD_CONFIG.recording_dir),
    )


@app.get("/api/services/status", response_model=ServicesStatusResponse)
async def services_status() -> ServicesStatusResponse:
    return ServicesStatusResponse(services=service_controller.list_statuses())


@app.post("/api/services/start", response_model=ServiceActionResponse)
async def service_start(req: ServiceActionRequest) -> ServiceActionResponse:
    try:
        return service_controller.start(req.service_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/services/stop", response_model=ServiceActionResponse)
async def service_stop(req: ServiceActionRequest) -> ServiceActionResponse:
    try:
        return service_controller.stop(req.service_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/services/restart", response_model=ServiceActionResponse)
async def service_restart(req: ServiceActionRequest) -> ServiceActionResponse:
    try:
        return service_controller.restart(req.service_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/services/logs", response_model=ServiceLogsResponse)
async def service_logs(service_id: str, lines: int = Query(120, ge=1, le=500)) -> ServiceLogsResponse:
    try:
        return service_controller.logs(service_id, lines=lines)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/tracking/start", response_model=CommandResponse)
async def tracking_start() -> CommandResponse:
    return CommandResponse(ok=False, message="Backend OpenCV tracking has been removed")


@app.post("/api/tracking/stop", response_model=CommandResponse)
async def tracking_stop() -> CommandResponse:
    manager.stop_tracking()
    return CommandResponse(ok=True, message="Tracking is disabled")


@app.get("/api/tracking/status", response_model=TrackingStatusResponse)
async def tracking_status() -> TrackingStatusResponse:
    return TrackingStatusResponse(message="Backend OpenCV tracking has been removed")


@app.post("/api/tracking/upload", response_model=TrackingUploadResponse)
async def tracking_upload() -> TrackingUploadResponse:
    return TrackingUploadResponse(ok=False, message="Backend OpenCV tracking has been removed")


@app.get("/api/tracking/frame/{side}")
async def tracking_frame(side: str) -> Response:
    if side not in {"left", "right"}:
        raise HTTPException(status_code=404, detail="Tracking frame side must be left or right")
    raise HTTPException(status_code=404, detail="Backend OpenCV tracking has been removed")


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


@app.post("/api/calibration/start", response_model=CommandResponse)
async def calibration_start() -> CommandResponse:
    try:
        manager.start_calibration()
        return CommandResponse(ok=True, message="Calibration mode started")
    except Exception as exc:
        logger.exception("Failed to start calibration mode")
        return CommandResponse(ok=False, message=str(exc))


@app.post("/api/calibration/stop", response_model=CommandResponse)
async def calibration_stop() -> CommandResponse:
    try:
        manager.stop_calibration()
        return CommandResponse(ok=True, message="Calibration mode stopped")
    except Exception as exc:
        logger.exception("Failed to stop calibration mode")
        return CommandResponse(ok=False, message=str(exc))


@app.get("/api/calibration/status", response_model=CalibrationStatusResponse)
async def calibration_status() -> CalibrationStatusResponse:
    return manager.calibration_status()


@app.get("/api/calibration/images", response_model=CalibrationImagesResponse)
async def calibration_images() -> CalibrationImagesResponse:
    stages = ["intrinsics", "stereo"]
    return CalibrationImagesResponse(
        calibration_dir=str(BOARD_CONFIG.calibration_dir),
        cameras=[cam.name for cam in BOARD_CONFIG.cameras],
        stages=stages,
        pairs=_list_calibration_images(stages),
        message="Backend OpenCV calibration analysis has been removed; raw images are grouped by stage",
    )


@app.get("/api/calibration/images/{stage}/{cam_name}/{filename}/file")
async def calibration_stage_image_file(stage: str, cam_name: str, filename: str) -> FileResponse:
    try:
        path = _calibration_image_path(cam_name, filename, stage=stage)
        return FileResponse(path, media_type="image/jpeg", filename=filename)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/calibration/images/{cam_name}/{filename}/file")
async def calibration_image_file(cam_name: str, filename: str) -> FileResponse:
    try:
        path = _calibration_image_path(cam_name, filename)
        return FileResponse(path, media_type="image/jpeg", filename=filename)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/calibration/images/{stage}/{cam_name}/{filename}", response_model=CommandResponse)
async def calibration_stage_image_delete(stage: str, cam_name: str, filename: str) -> CommandResponse:
    try:
        path = _calibration_image_path(cam_name, filename, stage=stage)
        path.unlink()
        return CommandResponse(ok=True, message=f"Deleted {path}")
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/calibration/images/{cam_name}/{filename}", response_model=CommandResponse)
async def calibration_image_delete(cam_name: str, filename: str) -> CommandResponse:
    try:
        path = _calibration_image_path(cam_name, filename)
        path.unlink()
        return CommandResponse(ok=True, message=f"Deleted {path}")
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/calibration/{cam_name}/stream")
async def calibration_stream(cam_name: str) -> StreamingResponse:
    cam = _camera_by_name(cam_name)
    try:
        return StreamingResponse(
            manager.stream_calibration(cam),
            media_type=f"multipart/x-mixed-replace; boundary={PREVIEW_BOUNDARY}",
            headers={
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/calibration/save", response_model=CalibrationSaveResponse)
async def calibration_save(stage: str = Query("stereo")) -> CalibrationSaveResponse:
    try:
        files = manager.capture_calibration_pair(_normalize_calibration_stage(stage))
        return CalibrationSaveResponse(
            ok=True,
            message=f"Saved calibration pair: {len(files)} file(s)",
            files=[str(path) for path in files],
        )
    except Exception as exc:
        logger.exception("Failed to save calibration pair")
        return CalibrationSaveResponse(ok=False, message=str(exc), files=[])


@app.post("/api/calibration/save/{cam_name}", response_model=CalibrationSaveResponse)
async def calibration_save_camera(cam_name: str, stage: str = Query("intrinsics")) -> CalibrationSaveResponse:
    cam = _camera_by_name(cam_name)
    try:
        file_path = manager.capture_calibration_image(cam, _normalize_calibration_stage(stage))
        return CalibrationSaveResponse(ok=True, message=f"Saved {cam.name}: {file_path.name}", files=[str(file_path)])
    except Exception as exc:
        logger.exception("Failed to save calibration image")
        return CalibrationSaveResponse(ok=False, message=str(exc), files=[])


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
    for f in sorted(rec_dir.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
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
    if file_path.suffix.lower() == ".mp4":
        return _serve_mp4(file_path, filename=f"{file_path.stem}.mp4")
    return StreamingResponse(
        _stream_ffmpeg_convert(file_path),
        media_type="video/mp4",
        headers={"Content-Disposition": f'attachment; filename="{filename.rsplit(".", 1)[0]}.mp4"'},
    )


@app.get("/api/play/{filename}")
async def play_recording(filename: str) -> StreamingResponse:
    if manager.mode != Mode.IDLE:
        raise HTTPException(status_code=409, detail="Recording preview is only available when idle")
    file_path = _resolve_file(filename)
    if file_path.suffix.lower() == ".mp4":
        return _serve_mp4(file_path, filename=file_path.name)
    return StreamingResponse(
        _stream_ffmpeg_convert(file_path),
        media_type="video/mp4",
        headers={
            "Content-Disposition": f'inline; filename="{filename.rsplit(".", 1)[0]}.mp4"',
            "Cache-Control": "no-cache",
        },
    )


@app.post("/api/download_zip")
async def download_zip(
    req: FileBatchRequest,
    zip_format: str = Query("mp4", alias="format"),
) -> FileResponse:
    return _zip_response(req.filenames, zip_format)


@app.get("/api/download_zip")
async def download_zip_get(
    filenames: list[str] = Query(...),
    zip_format: str = Query("mp4", alias="format"),
) -> FileResponse:
    return _zip_response(filenames, zip_format)


def _zip_response(filenames: list[str], zip_format: str) -> FileResponse:
    zip_format = _normalize_zip_format(zip_format)
    paths = _resolve_batch(filenames)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    BOARD_CONFIG.snapshot_dir.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(
        prefix=f"recordings_{stamp}_",
        suffix=".zip",
        dir=str(BOARD_CONFIG.snapshot_dir),
        delete=False,
    )
    tmp_path = Path(tmp.name)
    tmp.close()
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_STORED) as zf:
            for path in paths:
                if zip_format == "mp4" and path.suffix.lower() != ".mp4":
                    _write_mp4_zip_entry(zf, path)
                else:
                    _write_zip_entry(zf, path, path.name)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return FileResponse(
        path=str(tmp_path),
        media_type="application/zip",
        filename=f"recordings_{zip_format}_{stamp}.zip",
        background=BackgroundTask(tmp_path.unlink, missing_ok=True),
    )


@app.post("/api/delete", response_model=CommandResponse)
async def delete_recordings(req: FileBatchRequest) -> CommandResponse:
    if manager.mode == Mode.RECORD:
        return CommandResponse(ok=False, message="Stop recording before deleting files")
    paths = _resolve_batch(req.filenames)
    deleted = 0
    for path in paths:
        try:
            path.unlink()
            deleted += 1
        except FileNotFoundError:
            pass
    return CommandResponse(ok=True, message=f"Deleted {deleted} file(s)")


def _resolve_file(filename: str) -> Path:
    file_path = BOARD_CONFIG.recording_dir / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    real_path = file_path.resolve()
    real_rec_dir = BOARD_CONFIG.recording_dir.resolve()
    try:
        real_path.relative_to(real_rec_dir)
    except ValueError:
        raise HTTPException(status_code=403, detail="Access denied")
    if not real_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return real_path


def _resolve_batch(filenames: list[str]) -> list[Path]:
    if not filenames:
        raise HTTPException(status_code=400, detail="No files selected")
    seen: set[str] = set()
    paths: list[Path] = []
    for filename in filenames:
        if filename in seen:
            continue
        seen.add(filename)
        paths.append(_resolve_file(filename))
    return paths


def _normalize_zip_format(zip_format: str) -> str:
    value = zip_format.lower()
    if value not in {"h264", "mp4"}:
        raise HTTPException(status_code=400, detail="format must be h264 or mp4")
    return value


def _write_zip_entry(zf: zipfile.ZipFile, path: Path, arcname: str) -> None:
    info = zipfile.ZipInfo(arcname, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_STORED
    with path.open("rb") as src, zf.open(info, "w") as dst:
        while True:
            chunk = src.read(1024 * 1024)
            if not chunk:
                break
            dst.write(chunk)


def _write_mp4_zip_entry(zf: zipfile.ZipFile, path: Path) -> None:
    tmp = tempfile.NamedTemporaryFile(
        prefix=f"{path.stem}_",
        suffix=".mp4",
        dir=str(BOARD_CONFIG.snapshot_dir),
        delete=False,
    )
    tmp_path = Path(tmp.name)
    tmp.close()
    try:
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", str(path), "-c", "copy", str(tmp_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        if result.returncode != 0:
            raise HTTPException(status_code=500, detail=f"MP4 conversion failed: {result.stderr[-400:]}")
        _write_zip_entry(zf, tmp_path, f"{path.stem}.mp4")
    finally:
        tmp_path.unlink(missing_ok=True)


def _serve_raw(filename: str) -> FileResponse:
    return FileResponse(
        path=str(_resolve_file(filename)),
        media_type="application/octet-stream",
        filename=filename,
    )


def _serve_mp4(path: Path, *, filename: str) -> FileResponse:
    return FileResponse(
        path=str(path),
        media_type="video/mp4",
        filename=filename,
    )


def _camera_by_name(cam_name: str):
    for cam in BOARD_CONFIG.cameras:
        if cam.name == cam_name:
            return cam
    raise HTTPException(status_code=404, detail=f"Camera not found: {cam_name}")


def _normalize_calibration_stage(stage: str) -> str:
    if stage not in {"intrinsics", "stereo"}:
        raise ValueError(f"Unsupported calibration stage: {stage}")
    return stage


def _list_calibration_images(stages: list[str]) -> list[CalibrationPairSample]:
    camera_names = [cam.name for cam in BOARD_CONFIG.cameras]
    grouped: dict[tuple[str, str], dict[str, CalibrationImageSample]] = {}

    for stage in stages:
        for cam_name in camera_names:
            cam_dir = BOARD_CONFIG.calibration_dir / stage / cam_name
            if not cam_dir.exists():
                continue
            for path in sorted(cam_dir.iterdir(), key=lambda item: item.stat().st_mtime):
                if path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
                    continue
                key = _calibration_group_key(path.name, cam_name, stage)
                image_url = "/api/calibration/images/" + "/".join(
                    [quote(stage), quote(cam_name), quote(path.name), "file"]
                )
                grouped.setdefault((stage, key), {})[cam_name] = CalibrationImageSample(
                    stage=stage,
                    camera=cam_name,
                    filename=path.name,
                    path=str(path),
                    image_url=image_url,
                    usable=True,
                    message="raw capture",
                )

    rows = [
        CalibrationPairSample(stage=stage, filename=key, cameras=list(cameras.values()))
        for (stage, key), cameras in grouped.items()
    ]
    return sorted(rows, key=lambda row: row.filename)


def _calibration_group_key(filename: str, cam_name: str, stage: str) -> str:
    prefix = f"{cam_name}_{stage}_"
    if filename.startswith(prefix):
        return f"{stage}_{filename.removeprefix(prefix)}"
    return filename


def _calibration_image_path(cam_name: str, filename: str, stage: str | None = None) -> Path:
    camera_names = {cam.name for cam in BOARD_CONFIG.cameras}
    if cam_name not in camera_names:
        raise ValueError(f"Unknown camera: {cam_name}")
    if Path(filename).name != filename:
        raise ValueError("Invalid calibration image filename")
    if stage is None:
        path = BOARD_CONFIG.calibration_dir / cam_name / filename
    else:
        path = BOARD_CONFIG.calibration_dir / _normalize_calibration_stage(stage) / cam_name / filename
    if path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
        raise ValueError("Unsupported calibration image suffix")
    if not path.exists():
        raise FileNotFoundError(path)
    return path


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
        app,
        host=BOARD_CONFIG.host,
        port=BOARD_CONFIG.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
