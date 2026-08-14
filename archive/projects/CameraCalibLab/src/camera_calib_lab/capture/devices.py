from __future__ import annotations

from typing import Protocol

import cv2
import numpy as np


class FrameSource(Protocol):
    def read(self) -> np.ndarray:
        ...

    def release(self) -> None:
        ...


class OpenCVCameraSource:
    def __init__(
        self,
        device: str | int,
        width_px: int | None = None,
        height_px: int | None = None,
        fps: float | None = None,
        pixel_format: str = "MJPG",
    ) -> None:
        self.device = device
        normalized: int | str = int(device) if str(device).isdigit() else device
        self.capture = cv2.VideoCapture(normalized)
        if pixel_format:
            self.capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*pixel_format[:4]))
        if width_px is not None:
            self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, int(width_px))
        if height_px is not None:
            self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, int(height_px))
        if fps is not None:
            self.capture.set(cv2.CAP_PROP_FPS, float(fps))

    def read(self) -> np.ndarray:
        if not self.capture.isOpened():
            raise RuntimeError(f"could not open camera device: {self.device}")
        ok, frame = self.capture.read()
        if not ok or frame is None:
            raise RuntimeError(f"could not read frame from camera device: {self.device}")
        return frame

    def release(self) -> None:
        self.capture.release()


def normalize_device_id(device: str | int) -> str:
    return str(device)
