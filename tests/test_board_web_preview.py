from pathlib import Path

from tennisbotcv_minimal.board_web.config import BoardConfig, CameraConfig, PipelineConfig
from tennisbotcv_minimal.board_web.models import Mode
from tennisbotcv_minimal.board_web.pipeline import (
    PREVIEW_BOUNDARY,
    ProcessManager,
    build_preview_pipeline,
)


def test_build_preview_pipeline_uses_low_bandwidth_selfpath_stream() -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = PipelineConfig(preview_width=160, preview_height=180, preview_fps=1, preview_jpeg_quality=25)

    cmd = build_preview_pipeline(cam, cfg)

    assert "device=/dev/self" in cmd
    assert "video/x-raw,framerate=1/1" in cmd
    assert "video/x-raw,format=RGB,width=160,height=180" in cmd
    assert "quality=25" in cmd
    assert "multipartmux" in cmd
    assert f"boundary={PREVIEW_BOUNDARY}" in cmd
    assert "fdsink" in cmd
    assert "mpph264enc" not in cmd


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
