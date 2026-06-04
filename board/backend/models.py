from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field, PrivateAttr


class Mode(str, Enum):
    IDLE = "idle"
    PREVIEW = "preview"
    RECORD = "record"
    CALIBRATION = "calibration"
    TRACKING = "tracking"


class TrackingSource(str, Enum):
    CAMERA = "camera"
    UPLOAD = "upload"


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


class TrackingStartRequest(BaseModel):
    source: TrackingSource = TrackingSource.CAMERA
    upload_id: str | None = None


class TrackingUploadResponse(CommandResponse):
    upload_id: str | None = None
    left_filename: str | None = None
    right_filename: str | None = None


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


class Vector3(BaseModel):
    x: float
    y: float
    z: float


class TrackingDetection2D(BaseModel):
    x: float
    y: float
    confidence: float
    bbox_x: float
    bbox_y: float
    bbox_w: float
    bbox_h: float


class TrackingObservation3D(BaseModel):
    frame_id: int
    timestamp: float
    position_m: Vector3
    confidence: float
    reprojection_error_px: float
    epipolar_error_px: float
    disparity_px: float


class TrackingState3D(BaseModel):
    frame_id: int
    timestamp: float
    position_m: Vector3
    velocity_mps: Vector3
    speed_mps: float
    confidence: float
    tracking_status: str
    source: str
    is_predicted_only: bool
    last_observation_age_ms: float


class TrackingPrediction3D(BaseModel):
    horizon_sec: float
    gravity_camera_mps2: Vector3
    future_position_m: Vector3
    future_points_m: list[Vector3] = Field(default_factory=list)


class TrackingTarget3D(BaseModel):
    frame_id: int
    timestamp: float
    camera_position_m: Vector3
    gazebo_position_m: Vector3
    time_to_target_sec: float
    topic: str
    target_frame_id: str


class TrackingStatusResponse(BaseModel):
    active: bool = False
    healthy: bool = False
    message: str = "tracking stopped"
    source: TrackingSource | None = None
    upload_id: str | None = None
    coordinate_frame: str = "rectified_left_camera"
    frame_id: int | None = None
    timestamp: float | None = None
    updated_at: float | None = None
    fps: float = 0.0
    latency_ms: float = 0.0
    calibration_path: str | None = None
    model_path: str | None = None
    left_detections: int = 0
    right_detections: int = 0
    matched: bool = False
    left_detection: TrackingDetection2D | None = None
    right_detection: TrackingDetection2D | None = None
    observation: TrackingObservation3D | None = None
    state: TrackingState3D | None = None
    prediction: TrackingPrediction3D | None = None
    target: TrackingTarget3D | None = None
    target_phase: str = "waiting"
    target_locked: bool = False
    target_message: str = "waiting for ball"
    target_observations: int = 0
    target_missing_frames: int = 0
    trail_m: list[Vector3] = Field(default_factory=list)
