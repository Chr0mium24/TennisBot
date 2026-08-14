import importlib
import json
from pathlib import Path
from io import BytesIO

import pytest

from board.backend.app import app as board_app
from board.backend.config import BoardConfig, CameraConfig, PipelineConfig
from board.backend.models import Mode
from board.backend.pipeline import (
    MJPEG_READ_SIZE,
    PREVIEW_BOUNDARY,
    ProcessManager,
    build_media_graph_commands,
    build_record_pipeline,
    build_stereo_record_pipeline,
    build_preview_pipeline,
    _iter_mjpeg_parts,
)
from board.backend.services import BoardServiceController


board_app_module = importlib.import_module("board.backend.app")


def test_board_web_root_is_overview_and_record_has_dedicated_route() -> None:
    route_paths = {getattr(route, "path", None) for route in board_app.routes}
    root_html = Path("board/static/index.html").read_text(encoding="utf-8")
    record_html = Path("board/static/record.html").read_text(encoding="utf-8")

    assert "/" in route_paths
    assert "/record" in route_paths
    assert "/live" not in route_paths
    assert "/services" in route_paths
    assert "板端总览" in root_html
    assert 'href="/record"' in root_html
    assert 'href="/live"' not in root_html
    assert 'href="/services"' in root_html
    assert "录制模式" in record_html
    assert 'class="active" href="/record"' in record_html


def test_board_static_pages_are_built_from_frontend_public() -> None:
    public_files = [
        "board.css",
        "index.html",
        "record.html",
        "calibration.html",
        "services.html",
    ]

    for filename in public_files:
        source = Path("board/frontend/public") / filename
        built = Path("board/static") / filename
        assert built.read_text(encoding="utf-8") == source.read_text(encoding="utf-8")


def test_record_and_calibration_pages_use_external_typescript_bundles() -> None:
    pages = {
        "record.html": "/static/record.js",
        "calibration.html": "/static/calibration.js",
    }

    for filename, bundle in pages.items():
        html = Path("board/frontend/public", filename).read_text(encoding="utf-8")
        assert f'<script type="module" src="{bundle}"></script>' in html
        assert "<script>" not in html
        assert "onclick=" not in html
        assert "onchange=" not in html
        assert Path("board/static", bundle.removeprefix("/static/")).is_file()


def test_board_service_controller_rejects_unknown_service() -> None:
    controller = BoardServiceController()

    with pytest.raises(KeyError, match="Unknown service"):
        controller.status("shell")


def test_build_record_pipeline_matches_board_mp4_defaults(tmp_path: Path) -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = PipelineConfig()

    cmd = build_record_pipeline(cam, cfg, tmp_path / "out.mp4")

    assert "device=/dev/main" in cmd
    assert "do-timestamp=true" in cmd
    assert "-e" in cmd
    assert "video/x-raw,format=NV12,width=3840,height=2160,framerate=30/1" in cmd
    assert "queue" in cmd
    assert "max-size-buffers=4" in cmd
    assert "videoconvert" not in cmd
    assert "bps=80000000" in cmd
    assert "bps-min=75000000" in cmd
    assert "bps-max=85000000" in cmd
    assert "gop=30" in cmd
    assert "level=51" in cmd
    assert "qp-init=10" in cmd
    assert "qp-min=1" in cmd
    assert "qp-max=20" in cmd
    assert "qp-min-i=1" in cmd
    assert "qp-max-i=20" in cmd
    assert "h264parse" in cmd
    assert "mp4mux" in cmd
    assert "location=" + str(tmp_path / "out.mp4") in cmd


def test_pipeline_config_capture_settings_can_be_overridden_by_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TENNISBOT_CAPTURE_WIDTH", "2560")
    monkeypatch.setenv("TENNISBOT_CAPTURE_HEIGHT", "1440")
    monkeypatch.setenv("TENNISBOT_CAPTURE_FPS", "60")
    monkeypatch.setenv("TENNISBOT_CAPTURE_FORMAT", "NV12")
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")

    cmd = build_record_pipeline(cam, PipelineConfig(), tmp_path / "out.mp4")

    assert "video/x-raw,format=NV12,width=2560,height=1440,framerate=60/1" in cmd


def test_board_config_can_use_single_local_usb_camera_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TENNISBOT_CAMERA_COUNT", "1")
    monkeypatch.setenv("TENNISBOT_CAM1_DEVICE", "/dev/video0")
    monkeypatch.setenv("TENNISBOT_CAPTURE_BACKEND", "opencv")

    cfg = BoardConfig()

    assert cfg.pipeline.capture_backend == "opencv"
    assert len(cfg.cameras) == 1
    assert cfg.cameras[0].name == "cam1"
    assert cfg.cameras[0].mainpath_device == "/dev/video0"
    assert cfg.cameras[0].selfpath_device == "/dev/video0"
    assert cfg.cameras[0].isp_media_device is None


def test_build_stereo_record_pipeline_uses_one_soft_synced_gst_pipeline(tmp_path: Path) -> None:
    cameras = (
        CameraConfig(name="cam1", mainpath_device="/dev/main1", selfpath_device="/dev/self1"),
        CameraConfig(name="cam2", mainpath_device="/dev/main2", selfpath_device="/dev/self2"),
    )
    cfg = PipelineConfig()
    output_paths = {
        "cam1": tmp_path / "cam1.mp4",
        "cam2": tmp_path / "cam2.mp4",
    }

    cmd = build_stereo_record_pipeline(cameras, cfg, output_paths)

    assert cmd[:2] == ["gst-launch-1.0", "-e"]
    assert "device=/dev/main1" in cmd
    assert "device=/dev/main2" in cmd
    assert cmd.count("do-timestamp=true") == 2
    assert cmd.count("video/x-raw,format=NV12,width=3840,height=2160,framerate=30/1") == 2
    assert "videoconvert" not in cmd
    assert cmd.count("mpph264enc") == 2
    assert cmd.count("mp4mux") == 2
    assert "location=" + str(tmp_path / "cam1.mp4") in cmd
    assert "location=" + str(tmp_path / "cam2.mp4") in cmd


def test_start_record_uses_single_process_for_dual_camera_soft_sync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cameras = (
        CameraConfig(name="cam1", mainpath_device="/dev/main1", selfpath_device="/dev/self1"),
        CameraConfig(name="cam2", mainpath_device="/dev/main2", selfpath_device="/dev/self2"),
    )
    cfg = BoardConfig(
        cameras=cameras,
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        pipeline=PipelineConfig(),
    )
    manager = ProcessManager(cfg)
    captured: list[list[str]] = []

    class FakeProcess:
        pid = 12345

        def __init__(self, cmd: list[str], **kwargs: object) -> None:
            captured.append(cmd)

        def poll(self) -> int | None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            return 0

    monkeypatch.setattr("board.backend.pipeline.configure_media_graph", lambda cameras, pipeline: None)
    monkeypatch.setattr("board.backend.pipeline.subprocess.Popen", FakeProcess)
    monkeypatch.setattr("board.backend.pipeline.os.getpgid", lambda pid: pid)
    monkeypatch.setattr("board.backend.pipeline.os.killpg", lambda pgid, sig: None)

    session = manager.start_record(session_time="20260607_120000")

    assert session == "20260607_120000"
    assert len(captured) == 1
    assert "device=/dev/main1" in captured[0]
    assert "device=/dev/main2" in captured[0]
    assert cmd_has_location(captured[0], tmp_path / "recordings" / "session_20260607_120000_cam1.mp4")
    assert cmd_has_location(captured[0], tmp_path / "recordings" / "session_20260607_120000_cam2.mp4")
    assert manager.camera_status(cameras[0]).running
    assert manager.camera_status(cameras[1]).running

    manager.stop_record()
    assert manager.mode == Mode.IDLE


def cmd_has_location(cmd: list[str], path: Path) -> bool:
    return "location=" + str(path) in cmd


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


def test_build_preview_pipeline_can_use_selfpath_stream() -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = PipelineConfig(preview_width=320, preview_height=180)

    cmd = build_preview_pipeline(cam, cfg, use_selfpath=True)

    assert "device=/dev/self" in cmd
    assert "video/x-raw,format=NV12,width=3840,height=2160,framerate=30/1" in cmd
    assert "videocrop" not in cmd
    assert "video/x-raw,format=RGB,width=320,height=180" in cmd


def test_calibration_preview_uses_mainpath_stream(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = BoardConfig(
        cameras=(cam,),
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        calibration_dir=tmp_path / "calibration",
        pipeline=PipelineConfig(),
    )
    manager = ProcessManager(cfg)

    class FakeStdout(BytesIO):
        def close(self) -> None:
            super().close()

    class FakeProcess:
        def __init__(self, cmd: list[str], **kwargs: object) -> None:
            captured["cmd"] = cmd
            captured["kwargs"] = kwargs
            self.pid = 12345
            self.stdout = FakeStdout(b"\xff\xd8preview\xff\xd9")

        def poll(self) -> int | None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            return 0

    monkeypatch.setattr("board.backend.pipeline.configure_media_graph", lambda cameras, pipeline: None)
    monkeypatch.setattr("board.backend.pipeline.subprocess.Popen", FakeProcess)
    monkeypatch.setattr("board.backend.pipeline.os.getpgid", lambda pid: pid)
    monkeypatch.setattr("board.backend.pipeline.os.killpg", lambda pgid, sig: None)

    frame = next(manager.stream_calibration(cam))

    assert b"preview" in frame
    assert "device=/dev/main" in captured["cmd"]
    assert "device=/dev/self" not in captured["cmd"]


def test_build_media_graph_commands_configures_rk3576_camera() -> None:
    cam = CameraConfig(
        name="camx",
        mainpath_device="/dev/main",
        selfpath_device="/dev/self",
        sensor_subdev="/dev/sensor",
        dphy_subdev="/dev/dphy",
        csi_subdev="/dev/csi",
        cif_subdev="/dev/cif",
        isp_media_device="/dev/media-isp",
    )

    commands = build_media_graph_commands(cam, PipelineConfig())

    assert ["v4l2-ctl", "-d", "/dev/sensor", "--set-subdev-fmt", "pad=0,width=3840,height=2160,code=0x300e"] in commands
    assert ["v4l2-ctl", "-d", "/dev/dphy", "--set-subdev-fmt", "pad=1,width=3840,height=2160,code=0x300e"] in commands
    assert [
        "media-ctl",
        "-d",
        "/dev/media-isp",
        "-V",
        '"rkisp-isp-subdev":2 [fmt:YUYV8_2X8/3840x2160 crop:(0,0)/3840x2160 colorspace:smpte170m quantization:full-range]',
    ] in commands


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


def test_calibration_mode_can_start_and_stop_without_camera_processes(tmp_path: Path) -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = BoardConfig(
        cameras=(cam,),
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        calibration_dir=tmp_path / "calibration",
        pipeline=PipelineConfig(),
    )
    manager = ProcessManager(cfg)

    manager.start_calibration()
    assert manager.mode == Mode.CALIBRATION
    assert manager.calibration_status().active

    manager.stop_calibration()
    assert manager.mode == Mode.IDLE


def test_calibration_status_reports_raw_capture_without_opencv(tmp_path: Path) -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = BoardConfig(
        cameras=(cam,),
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        calibration_dir=tmp_path / "calibration",
        pipeline=PipelineConfig(),
    )
    manager = ProcessManager(cfg)

    manager.start_calibration()
    status = manager.calibration_status()

    assert status.active
    assert status.ready_to_save
    assert not status.stable
    assert status.cameras[0].points == 0
    assert "OpenCV" in status.message


def test_calibration_capture_stops_active_preview_streams(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = BoardConfig(
        cameras=(cam,),
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        calibration_dir=tmp_path / "calibration",
        pipeline=PipelineConfig(),
    )
    manager = ProcessManager(cfg)
    manager.start_calibration()

    class FakePreviewProcess:
        pid = 12345

        def poll(self) -> int | None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            return 0

    manager._processes["calibration:camx:1"] = FakePreviewProcess()  # noqa: SLF001
    monkeypatch.setattr("board.backend.pipeline.os.getpgid", lambda pid: pid)
    monkeypatch.setattr("board.backend.pipeline.os.killpg", lambda pgid, sig: None)
    monkeypatch.setattr(manager, "capture_snapshot", lambda camera, output_path: output_path)

    saved = manager.capture_calibration_image(cam)

    assert saved.name.startswith("camx_intrinsics_")
    assert manager._processes == {}  # noqa: SLF001


def test_phase_capture_saves_manifest_frame_under_left_right_view(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = BoardConfig(
        cameras=(cam,),
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        calibration_dir=tmp_path / "calibration",
        pipeline=PipelineConfig(),
    )
    manager = ProcessManager(cfg)
    manager.start_calibration()

    def fake_snapshot(camera: CameraConfig, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"jpg")
        return output_path

    monkeypatch.setattr(manager, "capture_snapshot", fake_snapshot)

    saved = manager.capture_phase_image(cam, "left", "view001", "phase_00.png")

    assert saved == tmp_path / "calibration" / "phase" / "left" / "view001" / "phase_00.jpg"
    assert saved.read_bytes() == b"jpg"


def test_phase_capture_releases_active_opencv_calibration_stream(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = BoardConfig(
        cameras=(cam,),
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        calibration_dir=tmp_path / "calibration",
        pipeline=PipelineConfig(capture_backend="opencv"),
    )
    manager = ProcessManager(cfg)
    manager.start_calibration()

    class FakeCapture:
        released = False

        def release(self) -> None:
            self.released = True

        def isOpened(self) -> bool:
            return not self.released

    fake_capture = FakeCapture()
    manager._opencv_streams["calibration:camx:opencv:1"] = fake_capture  # noqa: SLF001

    def fake_snapshot(camera: CameraConfig, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"jpg")
        return output_path

    monkeypatch.setattr("board.backend.pipeline.time.sleep", lambda seconds: None)
    monkeypatch.setattr(manager, "capture_snapshot", fake_snapshot)

    saved = manager.capture_phase_image(cam, "left", "view001", "phase_00.png")

    assert saved.exists()
    assert fake_capture.released
    assert manager._opencv_streams == {}  # noqa: SLF001


def test_snapshot_capture_rejects_empty_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = BoardConfig(
        cameras=(cam,),
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        pipeline=PipelineConfig(),
    )
    manager = ProcessManager(cfg)
    output_path = tmp_path / "empty.jpg"

    class FakeProcess:
        returncode = 0
        stderr = BytesIO()

        def __init__(self, cmd: list[str], **kwargs: object) -> None:
            output_path.touch()

        def wait(self, timeout: float | None = None) -> int:
            return 0

    monkeypatch.setattr("board.backend.pipeline.configure_media_graph", lambda cameras, pipeline: None)
    monkeypatch.setattr("board.backend.pipeline.subprocess.Popen", FakeProcess)

    with pytest.raises(RuntimeError, match="empty"):
        manager.capture_snapshot(cam, output_path)

    assert not output_path.exists()


def test_calibration_images_lists_raw_stage_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = BoardConfig(
        cameras=(
            CameraConfig(name="cam1", mainpath_device="/dev/main1", selfpath_device="/dev/self1"),
            CameraConfig(name="cam2", mainpath_device="/dev/main2", selfpath_device="/dev/self2"),
        ),
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        calibration_dir=tmp_path / "calibration",
        pipeline=PipelineConfig(),
    )
    (cfg.calibration_dir / "intrinsics" / "cam1").mkdir(parents=True)
    (cfg.calibration_dir / "stereo" / "cam1").mkdir(parents=True)
    (cfg.calibration_dir / "stereo" / "cam2").mkdir(parents=True)
    (cfg.calibration_dir / "intrinsics" / "cam1" / "cam1_intrinsics_20260604_010203_004.jpg").write_bytes(b"jpg")
    (cfg.calibration_dir / "stereo" / "cam1" / "cam1_stereo_20260604_010204_005.jpg").write_bytes(b"jpg")
    (cfg.calibration_dir / "stereo" / "cam2" / "cam2_stereo_20260604_010204_005.jpg").write_bytes(b"jpg")
    monkeypatch.setattr(board_app_module, "BOARD_CONFIG", cfg)

    rows = board_app_module._list_calibration_images(["intrinsics", "stereo"])

    assert [row.stage for row in rows] == ["intrinsics", "stereo"]
    assert rows[0].filename == "intrinsics_20260604_010203_004.jpg"
    assert rows[0].cameras[0].camera == "cam1"
    assert rows[0].cameras[0].image_url == (
        "/api/calibration/images/intrinsics/cam1/cam1_intrinsics_20260604_010203_004.jpg/file"
    )
    assert rows[1].filename == "stereo_20260604_010204_005.jpg"
    assert {sample.camera for sample in rows[1].cameras} == {"cam1", "cam2"}


def test_phase_target_manifest_uses_configured_frame_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    manifest_dir = tmp_path / "phase_target"
    frames_dir = manifest_dir / "frames"
    frames_dir.mkdir(parents=True)
    frame_path = frames_dir / "phase_00.png"
    frame_path.write_bytes(b"png")
    manifest_path = manifest_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "target": {"active_pattern": "fringe_xy"},
                "display": {"frame_hold_ms": 900},
                "frames": [{"path": "frames/phase_00.png"}],
            }
        ),
        encoding="utf-8",
    )
    cfg = BoardConfig(
        cameras=(CameraConfig(name="cam1", mainpath_device="/dev/main1", selfpath_device="/dev/self1"),),
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        calibration_dir=tmp_path / "calibration",
        phase_manifest_path=manifest_path,
        pipeline=PipelineConfig(),
    )
    monkeypatch.setattr(board_app_module, "BOARD_CONFIG", cfg)

    loaded_path, manifest = board_app_module._load_phase_manifest()
    resolved = board_app_module._phase_frame_path(loaded_path, manifest, 0)

    assert loaded_path == manifest_path
    assert resolved == frame_path


def test_calibration_page_uses_stage_buttons_without_inline_delete_javascript() -> None:
    html = Path("board/frontend/public/calibration.html").read_text(encoding="utf-8")

    assert 'data-preview="cam1"' in html
    assert 'data-save-camera="cam1"' in html
    assert "保存 Cam1 内参图" in html
    assert "保存双目外参图" in html
    assert 'id="btnPhaseFullscreen"' in html
    assert 'id="phaseFullscreen"' in html
    assert 'id="btnPhasePreview"' in html
    assert 'id="phaseCameraPreview"' in html
    assert "deleteCalibrationImage(\\'" not in html


def test_phase_fullscreen_target_fills_available_display_area() -> None:
    css = Path("board/frontend/public/board.css").read_text(encoding="utf-8")

    assert ".phase-target-stage img" in css
    assert "width: 100%;" in css
    assert "height: 100%;" in css
    assert "object-fit: fill;" in css


def test_phase_panel_exposes_usb_camera_preview() -> None:
    html = Path("board/frontend/public/calibration.html").read_text(encoding="utf-8")
    css = Path("board/frontend/public/board.css").read_text(encoding="utf-8")

    assert "预览 USB 相机" in html
    assert "USB 相机预览" in html
    assert ".phase-camera-preview" in css
    assert "aspect-ratio: 16 / 9;" in css


def test_phase_capture_stops_after_one_target_round() -> None:
    source = Path("board/frontend/src/calibration.ts").read_text(encoding="utf-8")

    assert "completedRound" in source
    assert "已完成一轮" in source
    assert "exitPhaseFullscreen();" in source
    assert "(phaseFrameIndex + 1) % phaseFrames.length" not in source


def test_iter_mjpeg_parts_wraps_multiple_jpeg_frames() -> None:
    frame1 = b"\xff\xd8one\xff\xd9"
    frame2 = b"\xff\xd8two\xff\xd9"

    parts = list(_iter_mjpeg_parts(BytesIO(b"noise" + frame1 + frame2)))

    assert len(parts) == 2
    assert parts[0].startswith(f"--{PREVIEW_BOUNDARY}\r\n".encode())
    assert b"Content-Type: image/jpeg" in parts[0]
    assert frame1 in parts[0]
    assert frame2 in parts[1]


def test_iter_mjpeg_parts_does_not_wait_for_large_preview_frames() -> None:
    frame = b"\xff\xd8" + (b"small" * 100) + b"\xff\xd9"

    assert len(frame) < MJPEG_READ_SIZE
    part = next(_iter_mjpeg_parts(BytesIO(frame)))

    assert part.startswith(f"--{PREVIEW_BOUNDARY}\r\n".encode())
    assert frame in part
