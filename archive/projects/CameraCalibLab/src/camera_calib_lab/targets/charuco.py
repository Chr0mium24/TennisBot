from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2

from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.registries.targets import register_target
from camera_calib_lab.targets.base import StaticTargetPlugin

DEFAULT_CHARUCO_PARAMETERS = {
    "squares_x": 7,
    "squares_y": 5,
    "square_length_m": 0.04,
    "marker_length_m": 0.03,
    "dictionary": "DICT_4X4_50",
}


def predefined_dictionary(name: str) -> cv2.aruco.Dictionary:
    dictionary_id = getattr(cv2.aruco, name, None)
    if dictionary_id is None:
        raise ValueError(f"Unknown OpenCV ArUco dictionary: {name}")
    return cv2.aruco.getPredefinedDictionary(dictionary_id)


def charuco_board_from_spec(spec: TargetSpec) -> cv2.aruco.CharucoBoard:
    params = {**DEFAULT_CHARUCO_PARAMETERS, **spec.parameters}
    dictionary = predefined_dictionary(str(params["dictionary"]))
    return cv2.aruco.CharucoBoard(
        (int(params["squares_x"]), int(params["squares_y"])),
        float(params["square_length_m"]),
        float(params["marker_length_m"]),
        dictionary,
    )


def generate_charuco_image(
    spec: TargetSpec,
    image_size: tuple[int, int] = (1600, 1100),
    margin_px: int = 40,
    border_bits: int = 1,
) -> Any:
    board = charuco_board_from_spec(spec)
    return board.generateImage(tuple(int(value) for value in image_size), marginSize=int(margin_px), borderBits=int(border_bits))


def write_charuco_board_image(
    spec: TargetSpec,
    output_path: Path,
    image_size: tuple[int, int] = (1600, 1100),
    margin_px: int = 40,
) -> dict[str, Any]:
    image = generate_charuco_image(spec, image_size=image_size, margin_px=margin_px)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output_path), image):
        raise RuntimeError(f"failed to write ChArUco board image: {output_path}")
    metadata = {
        "target": spec.to_json_dict(),
        "image_size_px": [int(image_size[0]), int(image_size[1])],
        "margin_px": int(margin_px),
    }
    metadata_path = output_path.with_suffix(output_path.suffix + ".json")
    metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return metadata


register_target(
    StaticTargetPlugin(
        id="charuco.board",
        name="ChArUco board",
        target_type="charuco",
        parameters=DEFAULT_CHARUCO_PARAMETERS,
    )
)
