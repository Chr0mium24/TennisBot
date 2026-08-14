from __future__ import annotations

import cv2
import numpy as np


DEFAULT_PREVIEW_MAX_SIZE = (1280, 720)
_PREVIEW_WINDOWS: set[str] = set()


def fullscreen_window_name(target_id: str) -> str:
    return f"CameraCalibLab Target {target_id}"


def show_frame(window_name: str, frame: np.ndarray) -> None:
    cv2.imshow(window_name, frame)


def show_preview_frame(
    window_name: str,
    frame: np.ndarray,
    max_size: tuple[int, int] = DEFAULT_PREVIEW_MAX_SIZE,
) -> None:
    display_size = preview_display_size(frame.shape, max_size=max_size)
    display_frame = resized_preview_frame(frame, display_size)
    if window_name not in _PREVIEW_WINDOWS:
        cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(window_name, display_size[0], display_size[1])
        _PREVIEW_WINDOWS.add(window_name)
    cv2.imshow(window_name, display_frame)


def preview_display_size(frame_shape: tuple[int, ...], max_size: tuple[int, int] = DEFAULT_PREVIEW_MAX_SIZE) -> tuple[int, int]:
    height, width = int(frame_shape[0]), int(frame_shape[1])
    max_width, max_height = max_size
    if width <= max_width and height <= max_height:
        return width, height
    scale = min(max_width / width, max_height / height)
    return max(1, int(round(width * scale))), max(1, int(round(height * scale)))


def resized_preview_frame(frame: np.ndarray, display_size: tuple[int, int]) -> np.ndarray:
    height, width = frame.shape[:2]
    if display_size == (width, height):
        return frame
    return cv2.resize(frame, display_size, interpolation=cv2.INTER_AREA)


def wait_key(delay_ms: int = 30) -> int:
    return int(cv2.waitKey(delay_ms) & 0xFF)


def destroy_window(window_name: str) -> None:
    _PREVIEW_WINDOWS.discard(window_name)
    cv2.destroyWindow(window_name)


def make_fullscreen(window_name: str) -> None:
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(window_name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
