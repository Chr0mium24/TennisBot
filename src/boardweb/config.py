from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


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
    recording_dir: Path = Path("/userdata/recordings")
    snapshot_dir: Path = Path("/tmp/board_web_snapshots")
    calibration_dir: Path = Path("/userdata/calibration/charuco_pairs")
    pipeline: PipelineConfig = field(default_factory=PipelineConfig)
    charuco: CharucoConfig = field(default_factory=CharucoConfig)
    host: str = "0.0.0.0"
    port: int = 80


BOARD_CONFIG = BoardConfig()
