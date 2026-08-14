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


def _env_optional_str(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None or value == "":
        return None
    return value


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
    capture_backend: str = field(default_factory=lambda: _env_str("TENNISBOT_CAPTURE_BACKEND", "gstreamer"))
    width: int = field(default_factory=lambda: _env_int("TENNISBOT_CAPTURE_WIDTH", 3840))
    height: int = field(default_factory=lambda: _env_int("TENNISBOT_CAPTURE_HEIGHT", 2160))
    fps: int = field(default_factory=lambda: _env_int("TENNISBOT_CAPTURE_FPS", 30))
    source_format: str = field(default_factory=lambda: _env_str("TENNISBOT_CAPTURE_FORMAT", "NV12"))
    sensor_width: int = field(default_factory=lambda: _env_int("TENNISBOT_SENSOR_WIDTH", 3840))
    sensor_height: int = field(default_factory=lambda: _env_int("TENNISBOT_SENSOR_HEIGHT", 2160))
    record_bps: int = field(default_factory=lambda: _env_int("TENNISBOT_RECORD_BPS", 80_000_000))
    record_bps_min: int = field(default_factory=lambda: _env_int("TENNISBOT_RECORD_BPS_MIN", 75_000_000))
    record_bps_max: int = field(default_factory=lambda: _env_int("TENNISBOT_RECORD_BPS_MAX", 85_000_000))
    record_gop: int = field(default_factory=lambda: _env_int("TENNISBOT_RECORD_GOP", 30))
    record_level: int = field(default_factory=lambda: _env_int("TENNISBOT_RECORD_LEVEL", 51))
    record_qp_init: int = field(default_factory=lambda: _env_int("TENNISBOT_RECORD_QP_INIT", 10))
    record_qp_min: int = field(default_factory=lambda: _env_int("TENNISBOT_RECORD_QP_MIN", 1))
    record_qp_max: int = field(default_factory=lambda: _env_int("TENNISBOT_RECORD_QP_MAX", 20))

    snapshot_jpeg_quality: int = field(default_factory=lambda: _env_int("TENNISBOT_SNAPSHOT_JPEG_QUALITY", 85))
    preview_width: int = field(default_factory=lambda: _env_int("TENNISBOT_PREVIEW_WIDTH", 320))
    preview_height: int = field(default_factory=lambda: _env_int("TENNISBOT_PREVIEW_HEIGHT", 180))
    preview_fps: int = field(default_factory=lambda: _env_int("TENNISBOT_PREVIEW_FPS", 2))
    preview_jpeg_quality: int = field(default_factory=lambda: _env_int("TENNISBOT_PREVIEW_JPEG_QUALITY", 35))


@dataclass(frozen=True)
class BoardConfig:
    cameras: tuple[CameraConfig, ...] = field(default_factory=lambda: _camera_configs_from_env())
    recording_dir: Path = field(default_factory=lambda: _env_path("TENNISBOT_RECORDING_DIR", "/userdata/recordings"))
    snapshot_dir: Path = field(default_factory=lambda: _env_path("TENNISBOT_SNAPSHOT_DIR", "/tmp/board_web_snapshots"))
    pipeline: PipelineConfig = field(default_factory=PipelineConfig)
    host: str = field(default_factory=lambda: _env_str("TENNISBOT_BOARD_HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: _env_int("TENNISBOT_BOARD_PORT", 8000))


def _camera_configs_from_env() -> tuple[CameraConfig, ...]:
    count_raw = os.environ.get("TENNISBOT_CAMERA_COUNT")
    if count_raw:
        count = max(1, int(count_raw))
        cameras = []
        for index in range(1, count + 1):
            prefix = f"TENNISBOT_CAM{index}_"
            name = _env_str(prefix + "NAME", f"cam{index}")
            mainpath = _env_str(prefix + "MAINPATH", _env_str(prefix + "DEVICE", f"/dev/video{index - 1}"))
            selfpath = _env_str(prefix + "SELFPATH", mainpath)
            cameras.append(
                CameraConfig(
                    name=name,
                    mainpath_device=mainpath,
                    selfpath_device=selfpath,
                    sensor_subdev=_env_optional_str(prefix + "SENSOR_SUBDEV"),
                    dphy_subdev=_env_optional_str(prefix + "DPHY_SUBDEV"),
                    csi_subdev=_env_optional_str(prefix + "CSI_SUBDEV"),
                    cif_subdev=_env_optional_str(prefix + "CIF_SUBDEV"),
                    isp_media_device=_env_optional_str(prefix + "ISP_MEDIA_DEVICE"),
                )
            )
        return tuple(cameras)
    return (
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
    )


BOARD_CONFIG = BoardConfig()
