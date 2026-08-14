from __future__ import annotations

import cv2
import numpy as np
import pytest

from camera_calib_lab.capture.devices import OpenCVCameraSource


def test_opencv_camera_source_requests_mjpg_resolution_and_fps(monkeypatch: pytest.MonkeyPatch) -> None:
    captures: list[FakeCapture] = []

    def fake_video_capture(device: int | str) -> FakeCapture:
        capture = FakeCapture(device)
        captures.append(capture)
        return capture

    monkeypatch.setattr(cv2, "VideoCapture", fake_video_capture)

    source = OpenCVCameraSource(0, width_px=3840, height_px=2160, fps=30.0)
    source.release()

    assert captures[0].device == 0
    props = {prop: value for prop, value in captures[0].set_calls}
    assert props[cv2.CAP_PROP_FOURCC] == cv2.VideoWriter_fourcc(*"MJPG")
    assert props[cv2.CAP_PROP_FRAME_WIDTH] == 3840
    assert props[cv2.CAP_PROP_FRAME_HEIGHT] == 2160
    assert props[cv2.CAP_PROP_FPS] == 30.0


class FakeCapture:
    def __init__(self, device: int | str) -> None:
        self.device = device
        self.set_calls: list[tuple[int, float]] = []
        self.released = False

    def set(self, prop: int, value: float) -> bool:
        self.set_calls.append((prop, value))
        return True

    def isOpened(self) -> bool:
        return True

    def read(self) -> tuple[bool, np.ndarray]:
        return True, np.zeros((8, 8, 3), dtype=np.uint8)

    def release(self) -> None:
        self.released = True
