from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name, default))


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return float(raw)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return int(raw)


def _env_str(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class CameraConfig:
    name: str
    mainpath_device: str
    selfpath_device: str
    sensor_subdev: str | None = None
    dphy_subdev: str | None = None
    csi_subdev: str | None = None
    cif_subdev: str | None = None
    isp_media_device: str | None = None


@dataclass(frozen=True)
class PipelineConfig:
    width: int = 1920
    height: int = 1080
    fps: int = 60
    source_format: str = "NV12"
    record_bps: int = 80_000_000
    record_bps_min: int = 75_000_000
    record_bps_max: int = 85_000_000
    record_gop: int = 60

    snapshot_jpeg_quality: int = 85
    preview_width: int = 320
    preview_height: int = 180
    preview_fps: int = 2
    preview_jpeg_quality: int = 35


@dataclass(frozen=True)
class CharucoConfig:
    squares_x: int = 7
    squares_y: int = 5
    square_length: float = 0.04
    marker_length: float = 0.03
    dictionary: str = "DICT_4X4_50"
    min_points: int = 6
    stable_frames: int = 5
    stable_rms_px: float = 2.5
    status_max_age_sec: float = 3.0


@dataclass(frozen=True)
class TrackingConfig:
    calibration_path: Path = field(
        default_factory=lambda: _env_path(
            "TENNISBOT_TRACKING_CALIBRATION",
            "data/calibration/current_stereo_charuco_20260525_021047_16pairs.json",
        )
    )
    yolo_model_path: Path = field(
        default_factory=lambda: _env_path("TENNISBOT_TRACKING_MODEL", "yolo/models/yolo/best.pt")
    )
    confidence_threshold: float = 0.05
    yolo_imgsz: int | None = 640
    yolo_device: str | None = None
    yolo_class_names: tuple[str, ...] = ()
    yolo_class_ids: tuple[int, ...] = (0,)

    source_path: str = "mainpath"
    max_fps: float = 10.0
    capture_width: int = 0
    capture_height: int = 0

    max_epipolar_error_px: float = 8.0
    min_disparity_px: float = 1.0
    max_disparity_px: float = 1800.0
    temporal_weight: float = 0.05

    process_noise: float = 1.0
    measurement_noise: float = 0.05
    prediction_horizon_sec: float = 0.8
    prediction_samples: int = 28
    gravity_camera_mps2: tuple[float, float, float] = (0.0, 9.81, 0.0)
    trail_points: int = 80

    target_topic: str = field(default_factory=lambda: _env_str("TENNISBOT_TARGET_TOPIC", "/omni3_api/target"))
    target_frame_id: str = field(default_factory=lambda: _env_str("TENNISBOT_TARGET_FRAME_ID", "world"))
    target_landing_axis: str = field(default_factory=lambda: _env_str("TENNISBOT_TARGET_LANDING_AXIS", "y"))
    target_landing_value_m: float = field(default_factory=lambda: _env_float("TENNISBOT_TARGET_LANDING_VALUE_M", 0.0))
    target_max_time_sec: float = field(default_factory=lambda: _env_float("TENNISBOT_TARGET_MAX_TIME_SEC", 4.0))
    target_min_observations: int = field(default_factory=lambda: _env_int("TENNISBOT_TARGET_MIN_OBSERVATIONS", 3))
    target_reset_missing_frames: int = field(default_factory=lambda: _env_int("TENNISBOT_TARGET_RESET_MISSING_FRAMES", 8))
    target_gazebo_x_axis: str = field(default_factory=lambda: _env_str("TENNISBOT_TARGET_GAZEBO_X_AXIS", "z"))
    target_gazebo_y_axis: str = field(default_factory=lambda: _env_str("TENNISBOT_TARGET_GAZEBO_Y_AXIS", "x"))
    target_gazebo_x_scale: float = field(default_factory=lambda: _env_float("TENNISBOT_TARGET_GAZEBO_X_SCALE", 1.0))
    target_gazebo_y_scale: float = field(default_factory=lambda: _env_float("TENNISBOT_TARGET_GAZEBO_Y_SCALE", 1.0))
    target_gazebo_x_offset_m: float = field(default_factory=lambda: _env_float("TENNISBOT_TARGET_GAZEBO_X_OFFSET_M", 0.0))
    target_gazebo_y_offset_m: float = field(default_factory=lambda: _env_float("TENNISBOT_TARGET_GAZEBO_Y_OFFSET_M", 0.0))


@dataclass(frozen=True)
class BoardConfig:
    cameras: tuple[CameraConfig, ...] = field(default_factory=lambda: (
        CameraConfig(
            name="cam1",
            mainpath_device="/dev/video22",
            selfpath_device="/dev/video23",
            sensor_subdev="/dev/v4l-subdev4",
            dphy_subdev="/dev/v4l-subdev3",
            csi_subdev="/dev/v4l-subdev2",
            cif_subdev="/dev/v4l-subdev6",
            isp_media_device="/dev/media2",
        ),
        CameraConfig(
            name="cam2",
            mainpath_device="/dev/video31",
            selfpath_device="/dev/video32",
            sensor_subdev="/dev/v4l-subdev9",
            dphy_subdev="/dev/v4l-subdev8",
            csi_subdev="/dev/v4l-subdev7",
            cif_subdev="/dev/v4l-subdev11",
            isp_media_device="/dev/media3",
        ),
    ))
    recording_dir: Path = field(default_factory=lambda: _env_path("TENNISBOT_RECORDING_DIR", "/userdata/recordings"))
    snapshot_dir: Path = field(default_factory=lambda: _env_path("TENNISBOT_SNAPSHOT_DIR", "/tmp/board_web_snapshots"))
    calibration_dir: Path = field(
        default_factory=lambda: _env_path("TENNISBOT_CALIBRATION_DIR", "/userdata/calibration/charuco_pairs")
    )
    pipeline: PipelineConfig = field(default_factory=PipelineConfig)
    charuco: CharucoConfig = field(default_factory=CharucoConfig)
    tracking: TrackingConfig = field(default_factory=TrackingConfig)
    host: str = "0.0.0.0"
    port: int = 80


BOARD_CONFIG = BoardConfig()
