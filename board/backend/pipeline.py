from __future__ import annotations

import logging
import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from typing import BinaryIO

import cv2
import numpy as np

try:
    from board.backend.config import BoardConfig, CameraConfig, CharucoConfig, PipelineConfig
    from board.backend.models import CalibrationCameraStatus, CalibrationStatusResponse, CameraStatus, Mode
except ModuleNotFoundError:
    from config import BoardConfig, CameraConfig, CharucoConfig, PipelineConfig
    from models import CalibrationCameraStatus, CalibrationStatusResponse, CameraStatus, Mode

logger = logging.getLogger(__name__)

PREVIEW_BOUNDARY = "tennisbot-preview"


def build_record_pipeline(
    cam: CameraConfig,
    cfg: PipelineConfig,
    output_path: Path,
) -> list[str]:
    src_caps = _source_caps(cfg)
    return [
        "gst-launch-1.0",
        "v4l2src",
        f"device={cam.mainpath_device}",
        "io-mode=mmap",
        "!",
        src_caps,
        "!",
        "mpph264enc",
        f"bps={cfg.record_bps}",
        f"bps-min={cfg.record_bps_min}",
        f"bps-max={cfg.record_bps_max}",
        f"gop={cfg.record_gop}",
        "!",
        "video/x-h264,stream-format=byte-stream",
        "!",
        "filesink",
        f"location={output_path}",
    ]


def build_snapshot_pipeline(
    cam: CameraConfig,
    cfg: PipelineConfig,
    output_path: Path,
) -> list[str]:
    src_caps = _source_caps(cfg)
    return [
        "gst-launch-1.0",
        "v4l2src",
        f"device={cam.mainpath_device}",
        "num-buffers=1",
        "!",
        src_caps,
        "!",
        "videoconvert",
        "!",
        "video/x-raw,format=RGB",
        "!",
        "jpegenc",
        f"quality={cfg.snapshot_jpeg_quality}",
        "!",
        "filesink",
        f"location={output_path}",
    ]


def build_preview_pipeline(
    cam: CameraConfig,
    cfg: PipelineConfig,
    *,
    use_selfpath: bool = False,
) -> list[str]:
    if use_selfpath:
        device = cam.selfpath_device
        src_caps = _source_caps(cfg)
        path_fix = []
    else:
        device = cam.mainpath_device
        src_caps = _source_caps(cfg)
        path_fix = []
    preview_rate_caps = f"video/x-raw,framerate={cfg.preview_fps}/1"
    preview_size_caps = (
        "video/x-raw,"
        f"format=RGB,width={cfg.preview_width},height={cfg.preview_height}"
    )
    return [
        "gst-launch-1.0",
        "-q",
        "v4l2src",
        f"device={device}",
        "io-mode=mmap",
        "!",
        src_caps,
        "!",
        *path_fix,
        "queue",
        "max-size-buffers=1",
        "leaky=downstream",
        "!",
        "videorate",
        "drop-only=true",
        "!",
        preview_rate_caps,
        "!",
        "videoconvert",
        "!",
        "videoscale",
        "!",
        preview_size_caps,
        "!",
        "jpegenc",
        f"quality={cfg.preview_jpeg_quality}",
        "!",
        "fdsink",
        "fd=1",
        "sync=false",
    ]


def build_media_graph_commands(cam: CameraConfig, cfg: PipelineConfig) -> list[list[str]]:
    commands: list[list[str]] = []
    fmt = f"pad=0,width={cfg.width},height={cfg.height},code=0x300e"
    if cam.sensor_subdev:
        commands.append(["v4l2-ctl", "-d", cam.sensor_subdev, "--set-subdev-fmt", fmt])
    if cam.dphy_subdev:
        commands.append(["v4l2-ctl", "-d", cam.dphy_subdev, "--set-subdev-fmt", fmt])
        commands.append([
            "v4l2-ctl",
            "-d",
            cam.dphy_subdev,
            "--set-subdev-fmt",
            f"pad=1,width={cfg.width},height={cfg.height},code=0x300e",
        ])
    if cam.csi_subdev:
        commands.append(["v4l2-ctl", "-d", cam.csi_subdev, "--set-subdev-fmt", fmt])
    if cam.cif_subdev:
        commands.append(["v4l2-ctl", "-d", cam.cif_subdev, "--set-subdev-fmt", fmt])
    if cam.isp_media_device:
        commands.append([
            "media-ctl",
            "-d",
            cam.isp_media_device,
            "-V",
            f'"rkisp-isp-subdev":0 [fmt:SGBRG10_1X10/{cfg.width}x{cfg.height} crop:(0,0)/{cfg.width}x{cfg.height}]',
        ])
        commands.append([
            "media-ctl",
            "-d",
            cam.isp_media_device,
            "-V",
            f'"rkisp-isp-subdev":2 [fmt:YUYV8_2X8/{cfg.width}x{cfg.height} crop:(0,0)/{cfg.width}x{cfg.height} colorspace:smpte170m quantization:full-range]',
        ])
    return commands


def configure_media_graph(cameras: tuple[CameraConfig, ...], cfg: PipelineConfig) -> None:
    for cam in cameras:
        for cmd in build_media_graph_commands(cam, cfg):
            try:
                result = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=2,
                    check=False,
                )
            except FileNotFoundError:
                logger.warning("Media graph setup tool not found: %s", cmd[0])
                return
            except subprocess.TimeoutExpired:
                logger.warning("Media graph setup timed out: %s", " ".join(cmd))
                continue
            if result.returncode != 0:
                logger.warning(
                    "Media graph setup failed (%s): %s",
                    result.returncode,
                    (result.stderr or result.stdout).strip(),
                )


def _source_caps(cfg: PipelineConfig) -> str:
    return (
        "video/x-raw,"
        f"format={cfg.source_format},"
        f"width={cfg.width},height={cfg.height},framerate={cfg.fps}/1"
    )


@dataclass
class _CalibrationFrameState:
    point_count: int = 0
    stable: bool = False
    stable_frames: int = 0
    last_update_time: float | None = None
    image_size: tuple[int, int] | None = None
    points_by_id: dict[int, tuple[float, float]] = field(default_factory=dict)


class CalibrationFrameAnalyzer:
    def __init__(self, camera_names: tuple[str, ...], cfg: CharucoConfig) -> None:
        self._cfg = cfg
        self._lock = threading.Lock()
        dictionary_id = getattr(cv2.aruco, cfg.dictionary)
        dictionary = cv2.aruco.getPredefinedDictionary(dictionary_id)
        self._board = cv2.aruco.CharucoBoard(
            (cfg.squares_x, cfg.squares_y),
            cfg.square_length,
            cfg.marker_length,
            dictionary,
        )
        self._detector = cv2.aruco.CharucoDetector(self._board)
        self._states = {name: _CalibrationFrameState() for name in camera_names}

    def reset(self) -> None:
        with self._lock:
            for name in self._states:
                self._states[name] = _CalibrationFrameState()

    def process_jpeg(self, cam_name: str, frame: bytes) -> bytes:
        with self._lock:
            image = cv2.imdecode(np.frombuffer(frame, dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                self._update_state(cam_name, {}, None)
                return frame

            charuco_corners, charuco_ids, marker_corners, marker_ids = self._detector.detectBoard(image)
            points = _charuco_points_by_id(charuco_corners, charuco_ids)
            self._update_state(cam_name, points, (image.shape[1], image.shape[0]))

            if marker_ids is not None and len(marker_ids) > 0:
                cv2.aruco.drawDetectedMarkers(image, marker_corners, marker_ids, (20, 180, 255))
            if charuco_ids is not None and len(charuco_ids) > 0:
                cv2.aruco.drawDetectedCornersCharuco(image, charuco_corners, charuco_ids, (30, 220, 80))
            _draw_calibration_badge(image, len(points), self._states[cam_name].stable)

            ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
            if not ok:
                return frame
            return encoded.tobytes()

    def status(self, *, active: bool) -> CalibrationStatusResponse:
        now = time.time()
        with self._lock:
            cameras = []
            for name, state in self._states.items():
                fresh = state.last_update_time is not None and now - state.last_update_time <= self._cfg.status_max_age_sec
                cameras.append(
                    CalibrationCameraStatus(
                        name=name,
                        points=state.point_count if fresh else 0,
                        stable=state.stable if fresh else False,
                        stable_frames=state.stable_frames if fresh else 0,
                        last_update_time=state.last_update_time,
                        image_size=state.image_size if fresh else None,
                    )
                )

        stable = active and bool(cameras) and all(camera.stable for camera in cameras)
        ready = stable and all(camera.points >= self._cfg.min_points for camera in cameras)
        if not active:
            message = "标定模式未启动"
        elif ready:
            message = "画面稳定，标定点识别稳定"
        else:
            message = "等待画面和标定点稳定"
        return CalibrationStatusResponse(
            active=active,
            stable=stable,
            ready_to_save=ready,
            message=message,
            cameras=cameras,
        )

    def _update_state(
        self,
        cam_name: str,
        points_by_id: dict[int, tuple[float, float]],
        image_size: tuple[int, int] | None,
    ) -> None:
        previous = self._states.get(cam_name, _CalibrationFrameState())
        stable_frames = _next_stable_frame_count(previous, points_by_id, self._cfg)
        self._states[cam_name] = _CalibrationFrameState(
            point_count=len(points_by_id),
            stable=stable_frames >= self._cfg.stable_frames,
            stable_frames=stable_frames,
            last_update_time=time.time(),
            image_size=image_size,
            points_by_id=points_by_id,
        )


def _charuco_points_by_id(
    corners: np.ndarray | None,
    ids: np.ndarray | None,
) -> dict[int, tuple[float, float]]:
    if corners is None or ids is None:
        return {}
    result: dict[int, tuple[float, float]] = {}
    flat_ids = ids.reshape(-1)
    flat_corners = corners.reshape(-1, 2)
    for marker_id, point in zip(flat_ids, flat_corners):
        result[int(marker_id)] = (float(point[0]), float(point[1]))
    return result


def _next_stable_frame_count(
    previous: _CalibrationFrameState,
    current: dict[int, tuple[float, float]],
    cfg: CharucoConfig,
) -> int:
    if len(current) < cfg.min_points:
        return 0
    if len(previous.points_by_id) < cfg.min_points:
        return 1
    common_ids = sorted(set(previous.points_by_id) & set(current))
    if len(common_ids) < cfg.min_points:
        return 1
    deltas = []
    for point_id in common_ids:
        prev_x, prev_y = previous.points_by_id[point_id]
        curr_x, curr_y = current[point_id]
        deltas.append((curr_x - prev_x) ** 2 + (curr_y - prev_y) ** 2)
    rms = float(np.sqrt(np.mean(deltas))) if deltas else float("inf")
    if rms <= cfg.stable_rms_px:
        return previous.stable_frames + 1
    return 1


def _draw_calibration_badge(image: np.ndarray, point_count: int, stable: bool) -> None:
    label = f"points {point_count} | {'stable' if stable else 'waiting'}"
    color = (30, 190, 80) if stable else (40, 170, 255)
    cv2.rectangle(image, (8, 8), (238, 42), (15, 18, 25), -1)
    cv2.putText(
        image,
        label,
        (18, 32),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.62,
        color,
        2,
        cv2.LINE_AA,
    )


class ProcessManager:
    def __init__(self, config: BoardConfig) -> None:
        self._config = config
        self._lock = threading.Lock()
        self._mode: Mode = Mode.IDLE
        self._processes: dict[str, subprocess.Popen[bytes]] = {}
        self._preview_counter = count(1)
        self._calibration_counter = count(1)
        self._calibration = CalibrationFrameAnalyzer(
            tuple(cam.name for cam in config.cameras),
            config.charuco,
        )
        self._recording_session: str | None = None
        self._recording_start: float | None = None

    @property
    def mode(self) -> Mode:
        return self._mode

    @property
    def recording_session(self) -> str | None:
        return self._recording_session

    @property
    def recording_start_time(self) -> float | None:
        return self._recording_start

    def camera_status(self, cam: CameraConfig) -> CameraStatus:
        with self._lock:
            for name, proc in self._processes.items():
                if self._process_camera_name(name) == cam.name and proc.poll() is None:
                    return CameraStatus(name=cam.name, pid=proc.pid, running=True)
        return CameraStatus(name=cam.name, pid=None, running=False)

    def start_preview(self) -> None:
        with self._lock:
            if self._mode == Mode.CALIBRATION:
                raise RuntimeError("Stop calibration mode before starting preview")
            if self._mode == Mode.TRACKING:
                raise RuntimeError("Stop live tracking before starting preview")
            if self._mode == Mode.IDLE:
                self._mode = Mode.PREVIEW
                self._recording_session = None
                self._recording_start = None

    def stop_preview(self) -> None:
        with self._lock:
            self._kill_matching(lambda name: self._is_preview_process(name))
            if self._mode == Mode.PREVIEW:
                self._mode = Mode.IDLE
                self._recording_session = None
                self._recording_start = None

    def stream_preview(self, cam: CameraConfig) -> Iterator[bytes]:
        key = f"preview:{cam.name}:{next(self._preview_counter)}"
        with self._lock:
            if self._mode == Mode.CALIBRATION:
                raise RuntimeError("Stop calibration mode before starting preview")
            if self._mode == Mode.TRACKING:
                raise RuntimeError("Stop live tracking before starting preview")
            if self._mode != Mode.RECORD:
                self._configure_media_graph()
            cmd = build_preview_pipeline(
                cam,
                self._config.pipeline,
                use_selfpath=self._mode == Mode.RECORD,
            )
            logger.info("Starting live preview %s: %s", cam.name, " ".join(cmd))
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                preexec_fn=os.setsid,
            )
            if self._mode == Mode.IDLE:
                self._mode = Mode.PREVIEW
            self._processes[key] = proc
        try:
            if proc.stdout is None:
                raise RuntimeError(f"Preview pipeline did not expose stdout for {cam.name}")
            yield from _iter_mjpeg_parts(proc.stdout)
        finally:
            if proc.stdout is not None:
                proc.stdout.close()
            with self._lock:
                self._kill_matching(lambda name: name == key)
                if self._mode == Mode.PREVIEW and not self._has_running_preview():
                    self._mode = Mode.IDLE

    def start_calibration(self) -> None:
        with self._lock:
            if self._mode == Mode.RECORD:
                raise RuntimeError("Stop recording before starting calibration mode")
            if self._mode == Mode.TRACKING:
                raise RuntimeError("Stop live tracking before starting calibration mode")
            self._kill_matching(lambda name: self._is_preview_process(name) or self._is_calibration_process(name))
            self._calibration.reset()
            self._mode = Mode.CALIBRATION
            self._recording_session = None
            self._recording_start = None

    def stop_calibration(self) -> None:
        with self._lock:
            self._kill_matching(lambda name: self._is_calibration_process(name))
            self._calibration.reset()
            if self._mode == Mode.CALIBRATION:
                self._mode = Mode.IDLE
                self._recording_session = None
                self._recording_start = None

    def stream_calibration(self, cam: CameraConfig) -> Iterator[bytes]:
        key = f"calibration:{cam.name}:{next(self._calibration_counter)}"
        with self._lock:
            if self._mode == Mode.RECORD:
                raise RuntimeError("Stop recording before starting calibration preview")
            if self._mode == Mode.TRACKING:
                raise RuntimeError("Stop live tracking before starting calibration preview")
            if self._mode == Mode.IDLE:
                self._calibration.reset()
                self._mode = Mode.CALIBRATION
            self._configure_media_graph()
            cmd = build_preview_pipeline(
                cam,
                self._config.pipeline,
                use_selfpath=True,
            )
            logger.info("Starting calibration preview %s: %s", cam.name, " ".join(cmd))
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                preexec_fn=os.setsid,
            )
            self._processes[key] = proc
        try:
            if proc.stdout is None:
                raise RuntimeError(f"Calibration pipeline did not expose stdout for {cam.name}")
            for frame in _iter_jpeg_frames(proc.stdout):
                yield _mjpeg_part(self._calibration.process_jpeg(cam.name, frame))
        finally:
            if proc.stdout is not None:
                proc.stdout.close()
            with self._lock:
                self._kill_matching(lambda name: name == key)

    def calibration_status(self) -> CalibrationStatusResponse:
        return self._calibration.status(active=self._mode == Mode.CALIBRATION)

    def start_record(self, session_time: str | None = None) -> str:
        with self._lock:
            if self._mode == Mode.CALIBRATION:
                raise RuntimeError("Stop calibration mode before starting recording")
            if self._mode == Mode.TRACKING:
                raise RuntimeError("Stop live tracking before starting recording")
            self._kill_matching(lambda name: self._is_record_process(name))
            if session_time:
                session = session_time
            else:
                session = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            self._config.recording_dir.mkdir(parents=True, exist_ok=True)
            self._configure_media_graph()
            for cam in self._config.cameras:
                output_path = self._config.recording_dir / f"session_{session}_{cam.name}.h264"
                cmd = build_record_pipeline(cam, self._config.pipeline, output_path)
                logger.info("Starting record %s: %s", cam.name, " ".join(cmd))
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    preexec_fn=os.setsid,
                )
                self._processes[f"record:{cam.name}"] = proc
            self._mode = Mode.RECORD
            self._recording_session = session
            self._recording_start = time.time()
            return session

    def start_tracking(self) -> None:
        with self._lock:
            if self._mode == Mode.RECORD:
                raise RuntimeError("Stop recording before starting live tracking")
            if self._mode == Mode.CALIBRATION:
                raise RuntimeError("Stop calibration mode before starting live tracking")
            self._kill_matching(lambda name: self._is_preview_process(name))
            self._mode = Mode.TRACKING
            self._recording_session = None
            self._recording_start = None

    def stop_tracking(self) -> None:
        with self._lock:
            if self._mode == Mode.TRACKING:
                self._mode = Mode.IDLE
                self._recording_session = None
                self._recording_start = None

    def stop_record(self) -> None:
        with self._lock:
            if self._mode != Mode.RECORD:
                return
            self._kill_matching(lambda name: self._is_record_process(name))
            self._mode = Mode.PREVIEW if self._has_running_preview() else Mode.IDLE
            self._recording_session = None
            self._recording_start = None

    def stop_all(self) -> None:
        with self._lock:
            self._kill_all()
            self._calibration.reset()
            self._mode = Mode.IDLE
            self._recording_session = None
            self._recording_start = None

    def capture_snapshot(self, cam: CameraConfig, output_path: Path | None = None) -> Path:
        snapshot_dir = self._config.snapshot_dir
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        if output_path is None:
            output_path = snapshot_dir / f"snapshot_{cam.name}.jpg"
        else:
            output_path.parent.mkdir(parents=True, exist_ok=True)
        self._configure_media_graph()
        cmd = build_snapshot_pipeline(cam, self._config.pipeline, output_path)
        logger.info("Capturing snapshot %s: %s", cam.name, " ".join(cmd))
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise RuntimeError(f"Snapshot capture timed out for {cam.name}")
        if proc.returncode != 0:
            stderr = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
            raise RuntimeError(f"Snapshot capture failed for {cam.name}: {stderr}")
        if not output_path.exists():
            raise RuntimeError(f"Snapshot file not created for {cam.name}")
        return output_path

    def capture_calibration_pair(self) -> list[Path]:
        status = self.calibration_status()
        if not status.ready_to_save:
            raise RuntimeError(status.message)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")[:-3]
        saved: list[Path] = []
        for cam in self._config.cameras:
            output_path = self._config.calibration_dir / cam.name / f"pair_{stamp}.jpg"
            saved.append(self.capture_snapshot(cam, output_path))
        return saved

    def _kill_all(self) -> None:
        self._kill_matching(lambda name: True)

    def _configure_media_graph(self) -> None:
        configure_media_graph(self._config.cameras, self._config.pipeline)

    def _kill_matching(self, predicate: Callable[[str], bool]) -> None:
        targets = [(name, proc) for name, proc in self._processes.items() if predicate(name)]
        for name, proc in targets:
            if proc.poll() is None:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGINT)
                except OSError:
                    pass
        for name, proc in targets:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except OSError:
                    proc.kill()
                proc.wait(timeout=2)
            self._processes.pop(name, None)

    def _has_running_preview(self) -> bool:
        return any(
            self._is_preview_process(name) and proc.poll() is None
            for name, proc in self._processes.items()
        )

    @staticmethod
    def _is_preview_process(name: str) -> bool:
        return name.startswith("preview:")

    @staticmethod
    def _is_record_process(name: str) -> bool:
        return name.startswith("record:")

    @staticmethod
    def _is_calibration_process(name: str) -> bool:
        return name.startswith("calibration:")

    @staticmethod
    def _process_camera_name(name: str) -> str:
        if name.startswith("preview:"):
            parts = name.split(":", 2)
            if len(parts) >= 2:
                return parts[1]
        if name.startswith("record:"):
            parts = name.split(":", 1)
            if len(parts) == 2:
                return parts[1]
        if name.startswith("calibration:"):
            parts = name.split(":", 2)
            if len(parts) >= 2:
                return parts[1]
        return name


def _iter_mjpeg_parts(stream: BinaryIO) -> Iterator[bytes]:
    for frame in _iter_jpeg_frames(stream):
        yield _mjpeg_part(frame)


def _mjpeg_part(frame: bytes) -> bytes:
    header = f"--{PREVIEW_BOUNDARY}\r\nContent-Type: image/jpeg\r\n".encode()
    return header + f"Content-Length: {len(frame)}\r\n\r\n".encode() + frame + b"\r\n"


def _iter_jpeg_frames(stream: BinaryIO) -> Iterator[bytes]:
    buffer = bytearray()
    while True:
        chunk = stream.read(65536)
        if not chunk:
            break
        buffer.extend(chunk)

        while True:
            start = buffer.find(b"\xff\xd8")
            if start < 0:
                buffer.clear()
                break
            if start:
                del buffer[:start]

            end = buffer.find(b"\xff\xd9", 2)
            if end < 0:
                break

            frame = bytes(buffer[: end + 2])
            del buffer[: end + 2]
            yield frame
