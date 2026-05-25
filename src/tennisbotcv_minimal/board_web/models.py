from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import BaseModel


class Mode(str, Enum):
    IDLE = "idle"
    PREVIEW = "preview"
    RECORD = "record"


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
