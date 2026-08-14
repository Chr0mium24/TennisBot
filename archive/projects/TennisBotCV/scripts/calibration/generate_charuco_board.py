#!/usr/bin/env python3

from __future__ import annotations

import argparse
from pathlib import Path

import cv2


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a printable ChArUco calibration board image")
    parser.add_argument("--output", required=True, help="Output image path, e.g. board.png")
    parser.add_argument("--squares-x", type=int, default=7)
    parser.add_argument("--squares-y", type=int, default=5)
    parser.add_argument("--square-length", type=float, default=0.04, help="Square size in meters")
    parser.add_argument("--marker-length", type=float, default=0.03, help="Marker size in meters")
    parser.add_argument("--dictionary", default="DICT_4X4_50")
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--margin-px", type=int, default=60)
    args = parser.parse_args()

    if args.squares_x < 2 or args.squares_y < 2:
        raise ValueError("squares-x and squares-y must be >= 2")
    if args.square_length <= 0 or args.marker_length <= 0:
        raise ValueError("square-length and marker-length must be positive")
    if args.marker_length >= args.square_length:
        raise ValueError("marker-length must be smaller than square-length")
    if args.dpi <= 0:
        raise ValueError("dpi must be positive")

    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, args.dictionary))
    board = cv2.aruco.CharucoBoard(
        (args.squares_x, args.squares_y),
        args.square_length,
        args.marker_length,
        dictionary,
    )

    pixels_per_meter = args.dpi / 0.0254
    width_px = int(round(args.squares_x * args.square_length * pixels_per_meter))
    height_px = int(round(args.squares_y * args.square_length * pixels_per_meter))
    if width_px <= 0 or height_px <= 0:
        raise ValueError("Computed board size is invalid; check square-length and dpi")

    image = board.generateImage((width_px, height_px), marginSize=args.margin_px)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ok = cv2.imwrite(str(output_path), image)
    if not ok:
        raise RuntimeError(f"Failed to write board image: {output_path}")

    board_width_mm = args.squares_x * args.square_length * 1000.0
    board_height_mm = args.squares_y * args.square_length * 1000.0
    print(f"saved board={output_path}")
    print(f"dictionary={args.dictionary}")
    print(f"grid={args.squares_x}x{args.squares_y}")
    print(f"square_length_m={args.square_length:.6f}")
    print(f"marker_length_m={args.marker_length:.6f}")
    print(f"print_size_mm={board_width_mm:.1f}x{board_height_mm:.1f}")
    print(f"image_size_px={width_px}x{height_px}")
    print(f"dpi={args.dpi}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
