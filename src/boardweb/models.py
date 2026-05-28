from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field


class Mode(str, Enum):
    IDLE = "idle"
    PREVIEW = "preview"
    RECORD = "record"
    CALIBRATION = "calibration"


class CameraStatus(BaseModel):
    name: str
    pid: int | None = None
    running: bool = False


class StatusResponse(BaseModel):
    mode: Mode
    cameras: list[CameraStatus]
    recording_session: str | None = None
    recording_start_time: float | None = None


class RecordingInfo(BaseModel):
    filename: str
    size_bytes: int
    mtime: float


class RecordingsResponse(BaseModel):
    recordings: list[RecordingInfo]


class CommandResponse(BaseModel):
    ok: bool
    message: str


class FileBatchRequest(BaseModel):
    filenames: list[str]


class CalibrationCameraStatus(BaseModel):
    name: str
    points: int = 0
    stable: bool = False
    stable_frames: int = 0
    last_update_time: float | None = None
    image_size: tuple[int, int] | None = None


class CalibrationStatusResponse(BaseModel):
    active: bool
    stable: bool
    ready_to_save: bool
    message: str
    cameras: list[CalibrationCameraStatus]


class CalibrationSaveResponse(CommandResponse):
    files: list[str] = Field(default_factory=list)
