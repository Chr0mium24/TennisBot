from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.registries.targets import register_target
from camera_calib_lab.targets.base import StaticTargetPlugin

DEFAULT_CIRCLE_GRID_PARAMETERS = {"cols": 11, "rows": 8, "spacing_m": 0.025, "asymmetric": False}


def generate_circle_grid_image(
    spec: TargetSpec,
    spacing_px: int = 72,
    margin_px: int = 72,
    radius_ratio: float = 0.28,
) -> np.ndarray:
    params = {**DEFAULT_CIRCLE_GRID_PARAMETERS, **spec.parameters}
    cols = int(params["cols"])
    rows = int(params["rows"])
    asymmetric = bool(params.get("asymmetric", False))
    x_extent = (cols - 1 + (0.5 if asymmetric else 0.0)) * spacing_px
    y_extent = (rows - 1) * spacing_px
    width = int(round(x_extent + 2 * margin_px))
    height = int(round(y_extent + 2 * margin_px))
    radius_px = max(3, int(round(spacing_px * radius_ratio)))
    image = np.full((height, width), 255, dtype=np.uint8)
    for row in range(rows):
        for col in range(cols):
            x_offset = 0.5 * spacing_px if asymmetric and row % 2 else 0.0
            x = int(round(margin_px + col * spacing_px + x_offset))
            y = int(round(margin_px + row * spacing_px))
            cv2.circle(image, (x, y), radius_px, 0, thickness=-1, lineType=cv2.LINE_AA)
    return image


def write_circle_grid_image(
    spec: TargetSpec,
    output_path: Path,
    spacing_px: int = 72,
    margin_px: int = 72,
) -> dict[str, Any]:
    image = generate_circle_grid_image(spec, spacing_px=spacing_px, margin_px=margin_px)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output_path), image):
        raise RuntimeError(f"failed to write circle-grid image: {output_path}")
    metadata = {
        "target": spec.to_json_dict(),
        "image_size_px": [int(image.shape[1]), int(image.shape[0])],
        "spacing_px": int(spacing_px),
        "margin_px": int(margin_px),
    }
    output_path.with_suffix(output_path.suffix + ".json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return metadata


register_target(
    StaticTargetPlugin(
        id="circle_grid.board",
        name="Circle grid",
        target_type="circle_grid",
        parameters=DEFAULT_CIRCLE_GRID_PARAMETERS,
    )
)
