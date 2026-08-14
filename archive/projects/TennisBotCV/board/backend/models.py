from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field, PrivateAttr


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


class CalibrationImageSample(BaseModel):
    stage: str = "intrinsics"
    camera: str
    filename: str
    path: str
    image_url: str = ""
    corners: int = 0
    reprojection_error_px: float | None = None
    usable: bool = False
    outlier: bool = False
    message: str = ""

    _corners: object | None = PrivateAttr(default=None)
    _ids: object | None = PrivateAttr(default=None)
    _image_size: tuple[int, int] | None = PrivateAttr(default=None)


class CalibrationPairSample(BaseModel):
    stage: str = "intrinsics"
    filename: str
    cameras: list[CalibrationImageSample] = Field(default_factory=list)


class CalibrationImagesResponse(BaseModel):
    calibration_dir: str
    cameras: list[str] = Field(default_factory=list)
    stages: list[str] = Field(default_factory=list)
    pairs: list[CalibrationPairSample] = Field(default_factory=list)
    message: str = ""
