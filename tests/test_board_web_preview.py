from pathlib import Path
from io import BytesIO

from boardweb.config import BoardConfig, CameraConfig, PipelineConfig
from boardweb.models import Mode
from boardweb.pipeline import (
    PREVIEW_BOUNDARY,
    ProcessManager,
    build_record_pipeline,
    build_preview_pipeline,
    _iter_mjpeg_parts,
)


def test_build_record_pipeline_records_dual_4k_high_bitrate_defaults(tmp_path: Path) -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = PipelineConfig()

    cmd = build_record_pipeline(cam, cfg, tmp_path / "out.h264")

    assert "device=/dev/main" in cmd
    assert "video/x-raw,format=NV21,width=3840,height=2160,framerate=30/1" in cmd
    assert "bps=80000000" in cmd
    assert "bps-min=75000000" in cmd
    assert "bps-max=85000000" in cmd
    assert "gop=30" in cmd


def test_build_preview_pipeline_uses_low_bandwidth_mainpath_stream() -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = PipelineConfig(preview_width=160, preview_height=180, preview_fps=1, preview_jpeg_quality=25)

    cmd = build_preview_pipeline(cam, cfg)

    assert "device=/dev/main" in cmd
    assert "video/x-raw,framerate=1/1" in cmd
    assert "video/x-raw,format=RGB,width=160,height=180" in cmd
    assert "quality=25" in cmd
    assert "fdsink" in cmd
    assert "mpph264enc" not in cmd
    assert "multipartmux" not in cmd


def test_build_preview_pipeline_can_use_cropped_selfpath_stream() -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = PipelineConfig(preview_width=320, preview_height=180)

    cmd = build_preview_pipeline(cam, cfg, use_selfpath=True)

    assert "device=/dev/self" in cmd
    assert "video/x-raw,format=NV21,width=1920,height=2160,framerate=30/1" in cmd
    assert "videocrop" in cmd
    assert "top=540" in cmd
    assert "bottom=540" in cmd
    assert "video/x-raw,format=RGB,width=320,height=180" in cmd


def test_preview_mode_can_start_and_stop_without_camera_processes(tmp_path: Path) -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = BoardConfig(
        cameras=(cam,),
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        pipeline=PipelineConfig(),
    )
    manager = ProcessManager(cfg)

    manager.start_preview()
    assert manager.mode == Mode.PREVIEW

    manager.stop_preview()
    assert manager.mode == Mode.IDLE


def test_iter_mjpeg_parts_wraps_multiple_jpeg_frames() -> None:
    frame1 = b"\xff\xd8one\xff\xd9"
    frame2 = b"\xff\xd8two\xff\xd9"

    parts = list(_iter_mjpeg_parts(BytesIO(b"noise" + frame1 + frame2)))

    assert len(parts) == 2
    assert parts[0].startswith(f"--{PREVIEW_BOUNDARY}\r\n".encode())
    assert b"Content-Type: image/jpeg" in parts[0]
    assert frame1 in parts[0]
    assert frame2 in parts[1]
