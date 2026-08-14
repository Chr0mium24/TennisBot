from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.registries.targets import register_target
from camera_calib_lab.targets.base import StaticTargetPlugin

DEFAULT_CHECKERBOARD_PARAMETERS = {"cols": 9, "rows": 6, "square_length_m": 0.025}


def generate_checkerboard_image(
    spec: TargetSpec,
    square_px: int = 80,
    margin_px: int = 40,
) -> np.ndarray:
    params = {**DEFAULT_CHECKERBOARD_PARAMETERS, **spec.parameters}
    inner_cols = int(params["cols"])
    inner_rows = int(params["rows"])
    square_cols = inner_cols + 1
    square_rows = inner_rows + 1
    width = square_cols * square_px + 2 * margin_px
    height = square_rows * square_px + 2 * margin_px
    image = np.full((height, width), 255, dtype=np.uint8)
    for row in range(square_rows):
        for col in range(square_cols):
            if (row + col) % 2 == 0:
                x0 = margin_px + col * square_px
                y0 = margin_px + row * square_px
                cv2.rectangle(image, (x0, y0), (x0 + square_px, y0 + square_px), 0, thickness=-1)
    return image


def write_checkerboard_image(
    spec: TargetSpec,
    output_path: Path,
    square_px: int = 80,
    margin_px: int = 40,
) -> dict[str, Any]:
    image = generate_checkerboard_image(spec, square_px=square_px, margin_px=margin_px)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output_path), image):
        raise RuntimeError(f"failed to write checkerboard image: {output_path}")
    metadata = {
        "target": spec.to_json_dict(),
        "image_size_px": [int(image.shape[1]), int(image.shape[0])],
        "square_px": int(square_px),
        "margin_px": int(margin_px),
    }
    output_path.with_suffix(output_path.suffix + ".json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return metadata


register_target(
    StaticTargetPlugin(
        id="checkerboard.board",
        name="Classic checkerboard",
        target_type="checkerboard",
        parameters=DEFAULT_CHECKERBOARD_PARAMETERS,
    )
)
