from pathlib import Path
from io import BytesIO

import cv2
import pytest

from board.backend.app import app as board_app
from board.backend.config import BoardConfig, CameraConfig, PipelineConfig
from board.backend.config import CharucoConfig, TrackingConfig
from board.backend.live_tracking import (
    _FirstLandingTargetGate,
    _predict_camera_frame,
    _target_from_state,
    build_tracking_capture_pipeline,
)
from board.backend.models import Mode
from board.backend.calibration_samples import analyze_calibration_images, delete_calibration_image
from board.backend.pipeline import (
    CalibrationFrameAnalyzer,
    PREVIEW_BOUNDARY,
    ProcessManager,
    build_media_graph_commands,
    build_record_pipeline,
    build_preview_pipeline,
    _iter_mjpeg_parts,
)
from board.backend.services import BoardServiceController
from tennisbotcv.stereo_types import BallObservation3D, BallState3D


def test_board_web_root_is_overview_and_record_has_dedicated_route() -> None:
    route_paths = {getattr(route, "path", None) for route in board_app.routes}
    root_html = Path("board/static/index.html").read_text(encoding="utf-8")
    record_html = Path("board/static/record.html").read_text(encoding="utf-8")

    assert "/" in route_paths
    assert "/record" in route_paths
    assert "/services" in route_paths
    assert "板端总览" in root_html
    assert 'href="/record"' in root_html
    assert 'href="/services"' in root_html
    assert "录制模式" in record_html
    assert 'class="active" href="/record"' in record_html


def test_board_static_pages_are_built_from_frontend_public() -> None:
    public_files = [
        "board.css",
        "index.html",
        "record.html",
        "calibration.html",
        "live.html",
        "services.html",
    ]

    for filename in public_files:
        source = Path("board/frontend/public") / filename
        built = Path("board/static") / filename
        assert built.read_text(encoding="utf-8") == source.read_text(encoding="utf-8")


def test_board_service_controller_rejects_unknown_service() -> None:
    controller = BoardServiceController()

    with pytest.raises(KeyError, match="Unknown service"):
        controller.status("shell")


def test_build_record_pipeline_records_dual_high_bitrate_defaults(tmp_path: Path) -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = PipelineConfig()

    cmd = build_record_pipeline(cam, cfg, tmp_path / "out.h264")

    assert "device=/dev/main" in cmd
    assert "video/x-raw,format=NV12,width=1920,height=1080,framerate=60/1" in cmd
    assert "bps=80000000" in cmd
    assert "bps-min=75000000" in cmd
    assert "bps-max=85000000" in cmd
    assert "gop=60" in cmd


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
    assert "video/x-raw,format=NV12,width=1920,height=1080,framerate=60/1" in cmd
    assert "videocrop" not in cmd
    assert "video/x-raw,format=RGB,width=320,height=180" in cmd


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

    assert ["v4l2-ctl", "-d", "/dev/sensor", "--set-subdev-fmt", "pad=0,width=1920,height=1080,code=0x300e"] in commands
    assert ["v4l2-ctl", "-d", "/dev/dphy", "--set-subdev-fmt", "pad=1,width=1920,height=1080,code=0x300e"] in commands
    assert [
        "media-ctl",
        "-d",
        "/dev/media-isp",
        "-V",
        '"rkisp-isp-subdev":2 [fmt:YUYV8_2X8/1920x1080 crop:(0,0)/1920x1080 colorspace:smpte170m quantization:full-range]',
    ] in commands


def test_build_tracking_capture_pipeline_uses_mainpath_camera() -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = TrackingConfig(source_path="mainpath")

    pipeline = build_tracking_capture_pipeline(cam, cfg, fps=30, image_size=(3840, 2160))

    assert "device=/dev/main" in pipeline
    assert "video/x-raw,format=NV12,width=3840,height=2160,framerate=30/1" in pipeline
    assert "appsink" in pipeline


def test_tracking_mode_blocks_preview_until_stopped(tmp_path: Path) -> None:
    cam = CameraConfig(name="camx", mainpath_device="/dev/main", selfpath_device="/dev/self")
    cfg = BoardConfig(
        cameras=(cam,),
        recording_dir=tmp_path / "recordings",
        snapshot_dir=tmp_path / "snapshots",
        pipeline=PipelineConfig(),
    )
    manager = ProcessManager(cfg)

    manager.start_tracking()
    assert manager.mode == Mode.TRACKING
    with pytest.raises(RuntimeError, match="live tracking"):
        manager.start_preview()

    manager.stop_tracking()
    assert manager.mode == Mode.IDLE


def test_camera_frame_prediction_uses_configured_gravity_vector() -> None:
    state = BallState3D(
        frame_id=5,
        timestamp=1.0,
        x=1.0,
        y=2.0,
        z=3.0,
        vx=0.5,
        vy=0.0,
        vz=-0.25,
        confidence=0.8,
        source="test",
        last_observation_age_ms=0.0,
        tracking_status="tracked",
        is_predicted_only=False,
        position_covariance=0.0,
        velocity_covariance=0.0,
    )
    cfg = TrackingConfig(prediction_horizon_sec=1.0, prediction_samples=3, gravity_camera_mps2=(0.0, 10.0, 0.0))

    prediction = _predict_camera_frame(state, cfg)

    assert prediction is not None
    assert prediction.future_position_m.x == pytest.approx(1.5)
    assert prediction.future_position_m.y == pytest.approx(7.0)
    assert prediction.future_position_m.z == pytest.approx(2.75)
    assert len(prediction.future_points_m) == 3


def test_tracking_target_maps_landing_to_gazebo_axes() -> None:
    state = BallState3D(
        frame_id=7,
        timestamp=123.0,
        x=0.5,
        y=-1.0,
        z=2.0,
        vx=0.2,
        vy=0.0,
        vz=0.4,
        confidence=0.9,
        source="test",
        last_observation_age_ms=0.0,
        tracking_status="tracked",
        is_predicted_only=False,
        position_covariance=0.0,
        velocity_covariance=0.0,
    )
    cfg = TrackingConfig(
        gravity_camera_mps2=(0.0, 10.0, 0.0),
        target_landing_axis="y",
        target_landing_value_m=0.0,
        target_gazebo_x_axis="z",
        target_gazebo_y_axis="x",
    )

    target = _target_from_state(state, cfg)

    assert target is not None
    assert target.time_to_target_sec == pytest.approx((0.2) ** 0.5, abs=1e-4)
    assert target.gazebo_position_m.x == pytest.approx(2.0 + 0.4 * target.time_to_target_sec, abs=1e-4)
    assert target.gazebo_position_m.y == pytest.approx(0.5 + 0.2 * target.time_to_target_sec, abs=1e-4)
    assert target.topic == "/omni3_api/target"


def test_first_landing_gate_locks_one_target_until_ball_clears() -> None:
    cfg = TrackingConfig(target_min_observations=2, target_reset_missing_frames=2)
    gate = _FirstLandingTargetGate(cfg)
    observation = BallObservation3D(
        frame_id=1,
        timestamp=1.0,
        x=0.0,
        y=-1.0,
        z=2.0,
        confidence=0.9,
        source="test",
        reprojection_error_px=0.0,
    )
    first_candidate = _target_from_state(_ball_state(frame_id=1, x=0.0), cfg)
    second_candidate = _target_from_state(_ball_state(frame_id=2, x=1.0), cfg)
    later_candidate = _target_from_state(_ball_state(frame_id=3, x=2.0), cfg)

    first = gate.update(observation, first_candidate)
    assert first.target is None
    assert first.phase == "tracking"

    second = gate.update(observation, second_candidate)
    assert second.target is second_candidate
    assert second.locked
    assert second.phase == "locked"

    later = gate.update(observation, later_candidate)
    assert later.target is second_candidate
    assert later.target is not later_candidate

    missing_once = gate.update(None, later_candidate)
    assert missing_once.target is second_candidate
    assert not missing_once.reset_track

    cleared = gate.update(None, later_candidate)
    assert cleared.target is None
    assert cleared.reset_track
    assert cleared.phase == "waiting"


def _ball_state(frame_id: int, x: float) -> BallState3D:
    return BallState3D(
        frame_id=frame_id,
        timestamp=float(frame_id),
        x=x,
        y=-1.0,
        z=2.0,
        vx=0.2,
        vy=0.0,
        vz=0.4,
        confidence=0.9,
        source="test",
        last_observation_age_ms=0.0,
        tracking_status="tracked",
        is_predicted_only=False,
        position_covariance=0.0,
        velocity_covariance=0.0,
    )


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


def test_calibration_analyzer_counts_points_and_reports_stable() -> None:
    cfg = CharucoConfig(stable_frames=2)
    analyzer = CalibrationFrameAnalyzer(("cam1", "cam2"), cfg)
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, cfg.dictionary))
    board = cv2.aruco.CharucoBoard(
        (cfg.squares_x, cfg.squares_y),
        cfg.square_length,
        cfg.marker_length,
        dictionary,
    )
    image = board.generateImage((700, 500), marginSize=30)
    ok, jpeg = cv2.imencode(".jpg", image)
    assert ok

    for _ in range(2):
        left = analyzer.process_jpeg("cam1", jpeg.tobytes())
        right = analyzer.process_jpeg("cam2", jpeg.tobytes())

    status = analyzer.status(active=True)

    assert left.startswith(b"\xff\xd8") and left.endswith(b"\xff\xd9")
    assert right.startswith(b"\xff\xd8") and right.endswith(b"\xff\xd9")
    assert [camera.points for camera in status.cameras] == [24, 24]
    assert [camera.stable for camera in status.cameras] == [True, True]
    assert status.ready_to_save


def test_calibration_image_analysis_lists_saved_charuco_images(tmp_path: Path) -> None:
    cfg = CharucoConfig()
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, cfg.dictionary))
    board = cv2.aruco.CharucoBoard(
        (cfg.squares_x, cfg.squares_y),
        cfg.square_length,
        cfg.marker_length,
        dictionary,
    )
    image = board.generateImage((700, 500), marginSize=30)
    for camera in ("cam1", "cam2"):
        camera_dir = tmp_path / camera
        camera_dir.mkdir()
        assert cv2.imwrite(str(camera_dir / "pair_001.jpg"), image)

    result = analyze_calibration_images(tmp_path, ("cam1", "cam2"), cfg)

    assert result.cameras == ["cam1", "cam2"]
    assert len(result.pairs) == 1
    assert result.pairs[0].filename == "pair_001.jpg"
    assert [sample.corners for sample in result.pairs[0].cameras] == [24, 24]


def test_delete_calibration_image_rejects_path_traversal(tmp_path: Path) -> None:
    camera_dir = tmp_path / "cam1"
    camera_dir.mkdir()
    image_path = camera_dir / "pair_001.jpg"
    image_path.write_bytes(b"not a real jpeg")

    deleted = delete_calibration_image(tmp_path, "cam1", "pair_001.jpg", ("cam1",))

    assert deleted == image_path
    assert not image_path.exists()
    with pytest.raises(ValueError, match="Invalid calibration image filename"):
        delete_calibration_image(tmp_path, "cam1", "../pair_002.jpg", ("cam1",))


def test_iter_mjpeg_parts_wraps_multiple_jpeg_frames() -> None:
    frame1 = b"\xff\xd8one\xff\xd9"
    frame2 = b"\xff\xd8two\xff\xd9"

    parts = list(_iter_mjpeg_parts(BytesIO(b"noise" + frame1 + frame2)))

    assert len(parts) == 2
    assert parts[0].startswith(f"--{PREVIEW_BOUNDARY}\r\n".encode())
    assert b"Content-Type: image/jpeg" in parts[0]
    assert frame1 in parts[0]
    assert frame2 in parts[1]
