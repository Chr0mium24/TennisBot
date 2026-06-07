#!/usr/bin/env python3

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

import cv2
import numpy as np


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def main() -> int:
    args = parse_args()
    image_dir = Path(args.image_dir)
    paths = sorted(path for path in image_dir.iterdir() if path.suffix.lower() in IMAGE_SUFFIXES)
    if not paths:
        raise ValueError(f"No calibration images found in {image_dir}")

    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, args.dictionary))
    board = cv2.aruco.CharucoBoard(
        (args.squares_x, args.squares_y),
        args.square_length,
        args.marker_length,
        dictionary,
    )
    detector = cv2.aruco.CharucoDetector(board)

    image_size: tuple[int, int] | None = None
    used_paths: list[Path] = []
    all_corners: list[np.ndarray] = []
    all_ids: list[np.ndarray] = []
    per_image: list[dict[str, object]] = []

    for path in paths:
        image = cv2.imread(str(path))
        if image is None:
            per_image.append({"file": path.name, "status": "unreadable", "corners": 0})
            continue
        current_size = (image.shape[1], image.shape[0])
        if image_size is None:
            image_size = current_size
        elif current_size != image_size:
            per_image.append(
                {
                    "file": path.name,
                    "status": "skipped_size_mismatch",
                    "corners": 0,
                    "image_size": list(current_size),
                }
            )
            continue

        corners, ids, _, _ = detector.detectBoard(image)
        count = 0 if ids is None else int(len(ids))
        if ids is None or corners is None or count < args.min_corners:
            per_image.append({"file": path.name, "status": "skipped_few_corners", "corners": count})
            continue

        used_paths.append(path)
        all_corners.append(corners)
        all_ids.append(ids)
        per_image.append({"file": path.name, "status": "used", "corners": count})
        print(f"{path.name}: corners={count}", flush=True)

    if image_size is None:
        raise ValueError("No readable images found.")
    if len(all_corners) < args.min_images:
        raise ValueError(f"Need at least {args.min_images} valid images, got {len(all_corners)}.")

    reprojection_error, camera_matrix, dist_coeffs, rvecs, tvecs = calibrate_charuco_camera(
        board,
        all_corners,
        all_ids,
        image_size,
    )
    view_errors = compute_view_errors(board, all_corners, all_ids, camera_matrix, dist_coeffs, rvecs, tvecs)
    fill_view_errors(per_image, used_paths, view_errors)

    output = {
        "camera": args.camera,
        "model": "charuco_mono_intrinsics",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": {
            "ssh_path": args.ssh_path,
            "local_image_dir": str(image_dir),
            "selection": args.selection,
        },
        "board": {
            "squares_x": args.squares_x,
            "squares_y": args.squares_y,
            "dictionary": args.dictionary,
            "square_length_m": args.square_length,
            "marker_length_m": args.marker_length,
            "measured_square_length_mm": args.measured_square_length_mm,
        },
        "image_size": list(image_size),
        "image_count": len(paths),
        "valid_image_count": len(all_corners),
        "reprojection_error": float(reprojection_error),
        "camera_matrix": camera_matrix.tolist(),
        "dist_coeffs": dist_coeffs.tolist(),
        "per_image": per_image,
    }

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"valid_images={len(all_corners)}/{len(paths)} image_size={image_size}", flush=True)
    print(f"reprojection_error={float(reprojection_error):.6f}px", flush=True)
    print(f"saved={output_path}", flush=True)
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Calibrate one camera from ChArUco images.")
    parser.add_argument("--image-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--camera", default="cam1")
    parser.add_argument("--ssh-path", default="")
    parser.add_argument("--selection", default="")
    parser.add_argument("--squares-x", type=int, default=7)
    parser.add_argument("--squares-y", type=int, default=5)
    parser.add_argument("--square-length", type=float, default=0.04)
    parser.add_argument("--marker-length", type=float, default=0.03)
    parser.add_argument("--measured-square-length-mm", type=float, default=0.0)
    parser.add_argument("--dictionary", default="DICT_4X4_50")
    parser.add_argument("--min-corners", type=int, default=6)
    parser.add_argument("--min-images", type=int, default=3)
    return parser.parse_args()


def calibrate_charuco_camera(
    board: cv2.aruco.CharucoBoard,
    charuco_corners: list[np.ndarray],
    charuco_ids: list[np.ndarray],
    image_size: tuple[int, int],
) -> tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...], tuple[np.ndarray, ...]]:
    calibrate_charuco = getattr(cv2.aruco, "calibrateCameraCharuco", None)
    if calibrate_charuco is not None:
        return calibrate_charuco(
            charucoCorners=charuco_corners,
            charucoIds=charuco_ids,
            board=board,
            imageSize=image_size,
            cameraMatrix=None,
            distCoeffs=None,
        )

    object_points = []
    image_points = []
    for corners, ids in zip(charuco_corners, charuco_ids):
        obj_pts, img_pts = board.matchImagePoints(corners, ids)
        if len(obj_pts) < 6:
            continue
        object_points.append(obj_pts.astype(np.float32))
        image_points.append(img_pts.astype(np.float32))

    if not object_points:
        raise ValueError("No valid ChArUco views found for mono calibration.")

    return cv2.calibrateCamera(
        objectPoints=object_points,
        imagePoints=image_points,
        imageSize=image_size,
        cameraMatrix=None,
        distCoeffs=None,
    )


def compute_view_errors(
    board: cv2.aruco.CharucoBoard,
    charuco_corners: list[np.ndarray],
    charuco_ids: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: tuple[np.ndarray, ...],
    tvecs: tuple[np.ndarray, ...],
) -> list[float]:
    errors: list[float] = []
    chessboard_corners = board.getChessboardCorners()
    for corners, ids, rvec, tvec in zip(charuco_corners, charuco_ids, rvecs, tvecs):
        ids_flat = ids.reshape(-1)
        object_points = np.asarray([chessboard_corners[int(marker_id)] for marker_id in ids_flat], dtype=np.float32)
        image_points = corners.reshape(-1, 2).astype(np.float32)
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        projected = projected.reshape(-1, 2)
        diff = projected - image_points
        errors.append(float(np.sqrt(np.mean(np.sum(diff * diff, axis=1)))))
    return errors


def fill_view_errors(per_image: list[dict[str, object]], used_paths: list[Path], view_errors: list[float]) -> None:
    errors_by_name = {path.name: error for path, error in zip(used_paths, view_errors)}
    for row in per_image:
        error = errors_by_name.get(str(row["file"]))
        if error is not None:
            row["reprojection_error_px"] = error


if __name__ == "__main__":
    raise SystemExit(main())
