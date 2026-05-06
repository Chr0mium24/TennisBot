from __future__ import annotations

import subprocess
import time
from pathlib import Path

import cv2
import numpy as np


class UVCCamera:
    """UVC 双摄像头数据流封装 (Linux V4L2 后端)."""

    def __init__(
        self,
        device_id: int = 0,
        resolution: tuple[int, int] = (3840, 2160),
        fps: float = 30.0,
        backend: int = cv2.CAP_V4L2,
    ) -> None:
        self._device_id = device_id
        self._resolution = resolution
        self._fps = fps
        self._cap: cv2.VideoCapture | None = None
        self._backend = backend

    @staticmethod
    def check_adb() -> bool:
        try:
            subprocess.run(["adb", "devices"], capture_output=True, check=True)
            return True
        except (FileNotFoundError, subprocess.CalledProcessError):
            return False

    @staticmethod
    def wifi_marker() -> str:
        result = subprocess.run(
            ["adb", "shell", "cat /oem/wifi_ssid_marker.txt | tail -c 5"],
            capture_output=True, text=True, timeout=5,
        )
        return result.stdout.strip()

    def switch(self, mode: str) -> None:
        if mode not in ("uvc_cam1", "uvc_cam2"):
            raise ValueError(f"Invalid mode: {mode}, expected uvc_cam1 or uvc_cam2")
        subprocess.run(
            ["adb", "shell", f"echo {mode} > /tmp/feat_sw/pipe"],
            check=True, timeout=5,
        )
        time.sleep(4)

    def open(self) -> None:
        self._cap = cv2.VideoCapture(self._device_id, self._backend)
        if not self._cap.isOpened():
            raise RuntimeError(f"无法打开摄像头 /dev/video{self._device_id}")
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._resolution[0])
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._resolution[1])
        self._cap.set(cv2.CAP_PROP_FPS, self._fps)

    def read(self) -> tuple[bool, np.ndarray | None]:
        if self._cap is None:
            raise RuntimeError("摄像头未打开，请先调用 open()")
        return self._cap.read()

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    @property
    def actual_width(self) -> float:
        if self._cap is None:
            return 0.0
        return self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)

    @property
    def actual_height(self) -> float:
        if self._cap is None:
            return 0.0
        return self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT)

    @property
    def actual_fps(self) -> float:
        if self._cap is None:
            return 0.0
        return self._cap.get(cv2.CAP_PROP_FPS)

    def __enter__(self) -> UVCCamera:
        self.open()
        return self

    def __exit__(self, *_: object) -> None:
        self.release()
