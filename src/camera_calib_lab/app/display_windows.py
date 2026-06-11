from __future__ import annotations

import cv2
import numpy as np


def fullscreen_window_name(target_id: str) -> str:
    return f"CameraCalibLab Target {target_id}"


def show_frame(window_name: str, frame: np.ndarray) -> None:
    cv2.imshow(window_name, frame)


def wait_key(delay_ms: int = 30) -> int:
    return int(cv2.waitKey(delay_ms) & 0xFF)


def destroy_window(window_name: str) -> None:
    cv2.destroyWindow(window_name)


def make_fullscreen(window_name: str) -> None:
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(window_name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
