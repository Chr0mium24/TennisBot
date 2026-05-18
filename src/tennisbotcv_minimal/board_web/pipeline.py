from __future__ import annotations

import logging
import os
import signal
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from tennisbotcv_minimal.board_web.config import BoardConfig, CameraConfig, PipelineConfig

from tennisbotcv_minimal.board_web.models import CameraStatus, Mode

logger = logging.getLogger(__name__)


def build_record_pipeline(
    cam: CameraConfig,
    cfg: PipelineConfig,
    output_path: Path,
) -> list[str]:
    src_caps = f"video/x-raw,format=NV21,width={cfg.width},height={cfg.height},framerate={cfg.fps}/1"
    return [
        "gst-launch-1.0",
        "v4l2src",
        f"device={cam.mainpath_device}",
        "io-mode=mmap",
        "!",
        src_caps,
        "!",
        "videoconvert",
        "!",
        "video/x-raw,format=NV12",
        "!",
        "mpph264enc",
        f"bps={cfg.record_bps}",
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
    src_caps = f"video/x-raw,format=NV21,width=1920,height=2160,framerate={cfg.fps}/1"
    return [
        "gst-launch-1.0",
        "v4l2src",
        f"device={cam.selfpath_device}",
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


class ProcessManager:
    def __init__(self, config: BoardConfig) -> None:
        self._config = config
        self._lock = threading.Lock()
        self._mode: Mode = Mode.IDLE
        self._processes: dict[str, subprocess.Popen[bytes]] = {}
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
        proc = self._processes.get(cam.name)
        if proc is not None and proc.poll() is None:
            return CameraStatus(name=cam.name, pid=proc.pid, running=True)
        return CameraStatus(name=cam.name, pid=None, running=False)

    def start_record(self, session_time: str | None = None) -> str:
        with self._lock:
            self._kill_all()
            if session_time:
                session = session_time
            else:
                session = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            self._config.recording_dir.mkdir(parents=True, exist_ok=True)
            procs: dict[str, subprocess.Popen[bytes]] = {}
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
                procs[cam.name] = proc
            self._processes = procs
            self._mode = Mode.RECORD
            self._recording_session = session
            self._recording_start = time.time()
            return session

    def stop_record(self) -> None:
        with self._lock:
            if self._mode != Mode.RECORD:
                return
            self._kill_all()
            self._mode = Mode.IDLE
            self._recording_session = None
            self._recording_start = None

    def stop_all(self) -> None:
        with self._lock:
            self._kill_all()
            self._mode = Mode.IDLE
            self._recording_session = None
            self._recording_start = None

    def capture_snapshot(self, cam: CameraConfig) -> Path:
        snapshot_dir = self._config.snapshot_dir
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        output_path = snapshot_dir / f"snapshot_{cam.name}.jpg"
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

    def _kill_all(self) -> None:
        for name, proc in self._processes.items():
            if proc.poll() is None:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGINT)
                except OSError:
                    pass
        for name, proc in self._processes.items():
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except OSError:
                    proc.kill()
                proc.wait(timeout=2)
        self._processes.clear()