from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.observations import ObservationSet, ObservationView


def draw_detection_overlay(
    image_path: Path,
    image_points: list[tuple[float, float]] | tuple[tuple[float, float], ...],
    output_path: Path,
    radius_px: int = 4,
) -> dict[str, Any]:
    image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"unreadable image: {image_path}")
    overlay = image.copy()
    for index, (x, y) in enumerate(image_points):
        center = (int(round(x)), int(round(y)))
        color = color_for_index(index)
        cv2.circle(overlay, center, radius_px, color, thickness=-1, lineType=cv2.LINE_AA)
        cv2.circle(overlay, center, radius_px + 2, (255, 255, 255), thickness=1, lineType=cv2.LINE_AA)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output_path), overlay):
        raise RuntimeError(f"failed to write overlay image: {output_path}")
    return {
        "kind": "detection_overlay",
        "source": str(image_path),
        "path": str(output_path),
        "point_count": len(image_points),
    }


def write_observation_overlays(
    observations: ObservationSet,
    output_dir: Path,
    max_views: int | None = None,
) -> list[dict[str, Any]]:
    artifacts = []
    for view in observations.views:
        if not view.accepted or not view.frame_paths or not view.image_points:
            continue
        if max_views is not None and len(artifacts) >= max_views:
            break
        artifacts.append(write_view_overlay(view, output_dir))
    return artifacts


def write_observation_overlays_from_payload(
    payload: dict[str, Any],
    output_dir: Path,
    max_views: int | None = None,
) -> list[dict[str, Any]]:
    artifacts = []
    for raw_view in payload.get("views", []):
        if not raw_view.get("accepted", False):
            continue
        frame_paths = [Path(path) for path in raw_view.get("frame_paths", [])]
        image_points = [tuple(point) for point in raw_view.get("image_points", [])]
        if not frame_paths or not image_points:
            continue
        if max_views is not None and len(artifacts) >= max_views:
            break
        view_id = str(raw_view.get("view_id", f"view{len(artifacts) + 1:03d}"))
        camera_id = str(raw_view.get("camera_id", "cam"))
        output_path = output_dir / f"{safe_name(camera_id)}_{safe_name(view_id)}.png"
        artifacts.append(draw_detection_overlay(frame_paths[0], image_points, output_path))
    return artifacts


def write_view_overlay(view: ObservationView, output_dir: Path) -> dict[str, Any]:
    output_path = output_dir / f"{safe_name(view.camera_id)}_{safe_name(view.view_id)}.png"
    return draw_detection_overlay(view.frame_paths[0], view.image_points, output_path)


def color_for_index(index: int) -> tuple[int, int, int]:
    hue = int((index * 37) % 180)
    hsv = np.uint8([[[hue, 210, 245]]])
    bgr = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)[0, 0]
    return int(bgr[0]), int(bgr[1]), int(bgr[2])


def safe_name(value: str) -> str:
    return "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in value)
