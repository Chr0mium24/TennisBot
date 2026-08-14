from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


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
    health: "BoardHealthResponse | None" = None


class RecordingInfo(BaseModel):
    filename: str
    size_bytes: int
    mtime: float


class RecordingsResponse(BaseModel):
    recordings: list[RecordingInfo]


class CommandResponse(BaseModel):
    ok: bool
    message: str


class BoardDiskStatus(BaseModel):
    path: str
    total_bytes: int
    used_bytes: int
    free_bytes: int
    used_percent: float


class BoardHealthResponse(BaseModel):
    hostname: str
    network_addresses: list[str] = Field(default_factory=list)
    disk: BoardDiskStatus | None = None
    load_average: tuple[float, float, float] | None = None
    cpu_count: int | None = None
    temperature_c: float | None = None


class ManagedServiceStatus(BaseModel):
    id: str
    name: str
    description: str
    unit: str
    load_state: str = "unknown"
    active_state: str = "unknown"
    sub_state: str = "unknown"
    enabled_state: str = "unknown"
    main_pid: int | None = None
    can_start: bool = False
    can_stop: bool = False
    can_restart: bool = False
    ok: bool = True
    message: str = ""


class ServicesStatusResponse(BaseModel):
    services: list[ManagedServiceStatus]


class ServiceActionRequest(BaseModel):
    service_id: str


class ServiceActionResponse(CommandResponse):
    service: ManagedServiceStatus | None = None


class ServiceLogsResponse(BaseModel):
    service_id: str
    unit: str
    lines: list[str] = Field(default_factory=list)
    ok: bool = True
    message: str = ""


class FileBatchRequest(BaseModel):
    filenames: list[str]
