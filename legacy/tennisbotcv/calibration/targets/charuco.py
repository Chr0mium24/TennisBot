from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2

from tennisbotcv.calibration.models import json_ready


@dataclass(frozen=True)
class CharucoBoardSpec:
    squares_x: int = 7
    squares_y: int = 5
    square_length_m: float = 0.04
    marker_length_m: float = 0.03
    dictionary: str = "DICT_4X4_50"
    dpi: int = 300
    margin_px: int = 60


@dataclass(frozen=True)
class CharucoBoardMetadata:
    output: str
    dictionary: str
    grid: list[int]
    square_length_m: float
    marker_length_m: float
    print_size_mm: list[float]
    image_size_px: list[int]
    dpi: int
    margin_px: int

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def validate_charuco_board_spec(spec: CharucoBoardSpec) -> None:
    if spec.squares_x < 2 or spec.squares_y < 2:
        raise ValueError("squares_x and squares_y must be >= 2")
    if spec.square_length_m <= 0 or spec.marker_length_m <= 0:
        raise ValueError("square_length_m and marker_length_m must be positive")
    if spec.marker_length_m >= spec.square_length_m:
        raise ValueError("marker_length_m must be smaller than square_length_m")
    if spec.dpi <= 0:
        raise ValueError("dpi must be positive")
    if not hasattr(cv2.aruco, spec.dictionary):
        raise ValueError(f"Unknown ArUco dictionary: {spec.dictionary}")


def create_charuco_board(spec: CharucoBoardSpec) -> cv2.aruco.CharucoBoard:
    validate_charuco_board_spec(spec)
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, spec.dictionary))
    return cv2.aruco.CharucoBoard(
        (spec.squares_x, spec.squares_y),
        spec.square_length_m,
        spec.marker_length_m,
        dictionary,
    )


def charuco_board_pixel_size(spec: CharucoBoardSpec) -> tuple[int, int]:
    validate_charuco_board_spec(spec)
    pixels_per_meter = spec.dpi / 0.0254
    width_px = int(round(spec.squares_x * spec.square_length_m * pixels_per_meter))
    height_px = int(round(spec.squares_y * spec.square_length_m * pixels_per_meter))
    if width_px <= 0 or height_px <= 0:
        raise ValueError("Computed board size is invalid; check square length and dpi")
    return width_px, height_px


def generate_charuco_board_image(spec: CharucoBoardSpec) -> Any:
    board = create_charuco_board(spec)
    return board.generateImage(charuco_board_pixel_size(spec), marginSize=spec.margin_px)


def write_charuco_board_image(path: Path, spec: CharucoBoardSpec) -> dict[str, Any]:
    image = generate_charuco_board_image(spec)
    path.parent.mkdir(parents=True, exist_ok=True)
    ok = cv2.imwrite(str(path), image)
    if not ok:
        raise RuntimeError(f"Failed to write board image: {path}")
    width_px, height_px = charuco_board_pixel_size(spec)
    return CharucoBoardMetadata(
        output=str(path),
        dictionary=spec.dictionary,
        grid=[spec.squares_x, spec.squares_y],
        square_length_m=spec.square_length_m,
        marker_length_m=spec.marker_length_m,
        print_size_mm=[
            spec.squares_x * spec.square_length_m * 1000.0,
            spec.squares_y * spec.square_length_m * 1000.0,
        ],
        image_size_px=[width_px, height_px],
        dpi=spec.dpi,
        margin_px=spec.margin_px,
    ).to_json_dict()
