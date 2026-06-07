from __future__ import annotations

import logging
import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from typing import BinaryIO

try:
    from board.backend.config import BoardConfig, CameraConfig, PipelineConfig
    from board.backend.models import CalibrationCameraStatus, CalibrationStatusResponse, CameraStatus, Mode
except ModuleNotFoundError:
    from config import BoardConfig, CameraConfig, PipelineConfig
    from models import CalibrationCameraStatus, CalibrationStatusResponse, CameraStatus, Mode

logger = logging.getLogger(__name__)

PREVIEW_BOUNDARY = "tennisbot-preview"
MJPEG_READ_SIZE = 4096


def build_record_pipeline(
    cam: CameraConfig,
    cfg: PipelineConfig,
    output_path: Path,
) -> list[str]:
    src_caps = _source_caps(cfg)
    return [
        "gst-launch-1.0",
        "-e",
        *_record_branch(cam, cfg, output_path, src_caps),
    ]


def build_stereo_record_pipeline(
    cameras: tuple[CameraConfig, ...],
    cfg: PipelineConfig,
    output_paths: dict[str, Path],
) -> list[str]:
    src_caps = _source_caps(cfg)
    cmd = ["gst-launch-1.0", "-e"]
    for cam in cameras:
        cmd.extend(_record_branch(cam, cfg, output_paths[cam.name], src_caps))
    return cmd


def _record_branch(
    cam: CameraConfig,
    cfg: PipelineConfig,
    output_path: Path,
    src_caps: str,
) -> list[str]:
    return [
        "v4l2src",
        f"device={cam.mainpath_device}",
        "io-mode=mmap",
        "do-timestamp=true",
        "!",
        src_caps,
        "!",
        "queue",
        "max-size-buffers=4",
        "max-size-bytes=0",
        "max-size-time=0",
        "!",
        "videoconvert",
        "!",
        "mpph264enc",
        f"bps={cfg.record_bps}",
        f"bps-min={cfg.record_bps_min}",
        f"bps-max={cfg.record_bps_max}",
        f"gop={cfg.record_gop}",
        f"level={cfg.record_level}",
        f"qp-init={cfg.record_qp_init}",
        f"qp-min={cfg.record_qp_min}",
        f"qp-max={cfg.record_qp_max}",
        f"qp-min-i={cfg.record_qp_min}",
        f"qp-max-i={cfg.record_qp_max}",
        "!",
        "h264parse",
        "!",
        "mp4mux",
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
    fmt = f"pad=0,width={cfg.sensor_width},height={cfg.sensor_height},code=0x300e"
    if cam.sensor_subdev:
        commands.append(["v4l2-ctl", "-d", cam.sensor_subdev, "--set-subdev-fmt", fmt])
    if cam.dphy_subdev:
        commands.append(["v4l2-ctl", "-d", cam.dphy_subdev, "--set-subdev-fmt", fmt])
        commands.append([
            "v4l2-ctl",
            "-d",
            cam.dphy_subdev,
            "--set-subdev-fmt",
            f"pad=1,width={cfg.sensor_width},height={cfg.sensor_height},code=0x300e",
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
            (
                f'"rkisp-isp-subdev":0 [fmt:SGBRG10_1X10/{cfg.sensor_width}x{cfg.sensor_height} '
                f'crop:(0,0)/{cfg.sensor_width}x{cfg.sensor_height}]'
            ),
        ])
        commands.append([
            "media-ctl",
            "-d",
            cam.isp_media_device,
            "-V",
            (
                f'"rkisp-isp-subdev":2 [fmt:YUYV8_2X8/{cfg.sensor_width}x{cfg.sensor_height} '
                f'crop:(0,0)/{cfg.sensor_width}x{cfg.sensor_height} '
                "colorspace:smpte170m quantization:full-range]"
            ),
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


class ProcessManager:
    def __init__(self, config: BoardConfig) -> None:
        self._config = config
        self._lock = threading.Lock()
        self._mode: Mode = Mode.IDLE
        self._processes: dict[str, subprocess.Popen[bytes]] = {}
        self._preview_counter = count(1)
        self._calibration_counter = count(1)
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
                if cam.name in self._process_camera_names(name) and proc.poll() is None:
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
            self._mode = Mode.CALIBRATION
            self._recording_session = None
            self._recording_start = None

    def stop_calibration(self) -> None:
        with self._lock:
            self._kill_matching(lambda name: self._is_calibration_process(name))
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
                self._mode = Mode.CALIBRATION
            self._configure_media_graph()
            cmd = build_preview_pipeline(cam, self._config.pipeline)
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
            yield from _iter_mjpeg_parts(proc.stdout)
        finally:
            if proc.stdout is not None:
                proc.stdout.close()
            with self._lock:
                self._kill_matching(lambda name: name == key)

    def calibration_status(self) -> CalibrationStatusResponse:
        active = self._mode == Mode.CALIBRATION
        return CalibrationStatusResponse(
            active=active,
            stable=False,
            ready_to_save=active,
            message=(
                "Backend OpenCV calibration analysis has been removed; raw capture is available"
                if active
                else "Calibration mode is not running"
            ),
            cameras=[
                CalibrationCameraStatus(name=cam.name, points=0, stable=False, stable_frames=0)
                for cam in self._config.cameras
            ],
        )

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
            if len(self._config.cameras) > 1:
                output_paths = {
                    cam.name: self._config.recording_dir / f"session_{session}_{cam.name}.mp4"
                    for cam in self._config.cameras
                }
                cmd = build_stereo_record_pipeline(self._config.cameras, self._config.pipeline, output_paths)
                camera_key = "+".join(cam.name for cam in self._config.cameras)
                logger.info("Starting soft-synced stereo record %s: %s", camera_key, " ".join(cmd))
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    preexec_fn=os.setsid,
                )
                self._processes[f"record:{camera_key}"] = proc
            else:
                for cam in self._config.cameras:
                    output_path = self._config.recording_dir / f"session_{session}_{cam.name}.mp4"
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
        if output_path.stat().st_size <= 0:
            output_path.unlink(missing_ok=True)
            raise RuntimeError(f"Snapshot file is empty for {cam.name}")
        return output_path

    def capture_calibration_image(self, cam: CameraConfig, stage: str = "intrinsics") -> Path:
        status = self.calibration_status()
        if not status.active:
            raise RuntimeError(status.message)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")[:-3]
        output_path = self._config.calibration_dir / stage / cam.name / f"{cam.name}_{stage}_{stamp}.jpg"
        self._stop_calibration_streams()
        return self.capture_snapshot(cam, output_path)

    def capture_calibration_pair(self, stage: str = "stereo") -> list[Path]:
        status = self.calibration_status()
        if not status.active:
            raise RuntimeError(status.message)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")[:-3]
        saved: list[Path] = []
        self._stop_calibration_streams()
        for cam in self._config.cameras:
            output_path = self._config.calibration_dir / stage / cam.name / f"{cam.name}_{stage}_{stamp}.jpg"
            saved.append(self.capture_snapshot(cam, output_path))
        return saved

    def _kill_all(self) -> None:
        self._kill_matching(lambda name: True)

    def _configure_media_graph(self) -> None:
        configure_media_graph(self._config.cameras, self._config.pipeline)

    def _stop_calibration_streams(self) -> None:
        with self._lock:
            self._kill_matching(lambda name: self._is_calibration_process(name))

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
    def _process_camera_names(name: str) -> set[str]:
        if name.startswith("preview:"):
            parts = name.split(":", 2)
            if len(parts) >= 2:
                return {parts[1]}
        if name.startswith("record:"):
            parts = name.split(":", 1)
            if len(parts) == 2:
                return {part for part in parts[1].split("+") if part}
        if name.startswith("calibration:"):
            parts = name.split(":", 2)
            if len(parts) >= 2:
                return {parts[1]}
        return {name}


def _iter_mjpeg_parts(stream: BinaryIO) -> Iterator[bytes]:
    for frame in _iter_jpeg_frames(stream):
        yield _mjpeg_part(frame)


def _mjpeg_part(frame: bytes) -> bytes:
    header = f"--{PREVIEW_BOUNDARY}\r\nContent-Type: image/jpeg\r\n".encode()
    return header + f"Content-Length: {len(frame)}\r\n\r\n".encode() + frame + b"\r\n"


def _iter_jpeg_frames(stream: BinaryIO) -> Iterator[bytes]:
    buffer = bytearray()
    while True:
        chunk = stream.read(MJPEG_READ_SIZE)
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
