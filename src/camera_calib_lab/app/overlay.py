from __future__ import annotations

import cv2
import numpy as np


def overlay_label(view_id: str, status: str) -> str:
    return f"{view_id} status={status}"


def draw_status_overlay(frame: np.ndarray, lines: list[str]) -> np.ndarray:
    output = frame.copy()
    if not lines:
        return output
    panel_height = 18 + 26 * len(lines)
    cv2.rectangle(output, (0, 0), (output.shape[1], panel_height), (20, 20, 20), thickness=-1)
    for index, line in enumerate(lines):
        cv2.putText(
            output,
            line,
            (16, 28 + 26 * index),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (245, 245, 245),
            thickness=2,
            lineType=cv2.LINE_AA,
        )
    return output


def draw_detection_points(frame: np.ndarray, points: tuple[tuple[float, float], ...]) -> np.ndarray:
    output = frame.copy()
    for index, (x, y) in enumerate(points):
        color = ((37 * index) % 255, (149 + 19 * index) % 255, (230 - 11 * index) % 255)
        center = (int(round(x)), int(round(y)))
        cv2.circle(output, center, 5, color, thickness=-1, lineType=cv2.LINE_AA)
        cv2.circle(output, center, 7, (255, 255, 255), thickness=1, lineType=cv2.LINE_AA)
    return output
