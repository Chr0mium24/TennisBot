from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name, default))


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
    width: int = 2560
    height: int = 1440
    fps: int = 30
    source_format: str = "NV21"
    sensor_width: int = 3840
    sensor_height: int = 2160
    record_bps: int = 80_000_000
    record_bps_min: int = 75_000_000
    record_bps_max: int = 85_000_000
    record_gop: int = 30
    record_level: int = 51
    record_qp_init: int = 10
    record_qp_min: int = 1
    record_qp_max: int = 20

    snapshot_jpeg_quality: int = 85
    preview_width: int = 320
    preview_height: int = 180
    preview_fps: int = 2
    preview_jpeg_quality: int = 35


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
    host: str = field(default_factory=lambda: _env_str("TENNISBOT_BOARD_HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: _env_int("TENNISBOT_BOARD_PORT", 8000))


BOARD_CONFIG = BoardConfig()
