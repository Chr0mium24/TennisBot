#!/usr/bin/env python3

from __future__ import annotations

import argparse
from pathlib import Path
import sys

import cv2
import numpy as np


MONO_CALIBRATION_CRITERIA = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-9)
REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"

if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from tennisbotcv.stereo_calib import create_stereo_calibration


def undistort_image_points(
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> list[np.ndarray]:
    corrected: list[np.ndarray] = []
    for points in image_points:
        undistorted = cv2.undistortPoints(
            points.reshape(-1, 1, 2),
            camera_matrix,
            dist_coeffs,
            P=camera_matrix,
        )
        corrected.append(undistorted.reshape(-1, 2).astype(np.float32))
    return corrected


def main() -> int:
    parser = argparse.ArgumentParser(description="Calibrate a stereo rig from paired ChArUco images")
    parser.add_argument("--left-dir", required=True)
    parser.add_argument("--right-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--squares-x", type=int, default=7)
    parser.add_argument("--squares-y", type=int, default=5)
    parser.add_argument("--square-length", type=float, default=0.04)
    parser.add_argument("--marker-length", type=float, default=0.03)
    parser.add_argument("--dictionary", default="DICT_4X4_50")
    args = parser.parse_args()

    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, args.dictionary))
    board = cv2.aruco.CharucoBoard((args.squares_x, args.squares_y), args.square_length, args.marker_length, dictionary)
    detector = cv2.aruco.CharucoDetector(board)

    left_paths = sorted([path for path in Path(args.left_dir).iterdir() if path.suffix.lower() in {".png", ".jpg", ".jpeg"}])
    right_paths = sorted([path for path in Path(args.right_dir).iterdir() if path.suffix.lower() in {".png", ".jpg", ".jpeg"}])
    if len(left_paths) != len(right_paths):
        raise ValueError("Left/right calibration image counts must match.")
    if not left_paths:
        raise ValueError("No calibration images found.")

    all_corners_left = []
    all_ids_left = []
    all_corners_right = []
    all_ids_right = []
    image_size: tuple[int, int] | None = None

    for index, (left_path, right_path) in enumerate(zip(left_paths, right_paths), start=1):
        left_image = cv2.imread(str(left_path))
        right_image = cv2.imread(str(right_path))
        if left_image is None or right_image is None:
            print(f"skip pair {index}: unreadable images", flush=True)
            continue
        if image_size is None:
            image_size = (left_image.shape[1], left_image.shape[0])

        left_charuco_corners, left_charuco_ids, _, _ = detector.detectBoard(left_image)
        right_charuco_corners, right_charuco_ids, _, _ = detector.detectBoard(right_image)
        left_count = 0 if left_charuco_ids is None else len(left_charuco_ids)
        right_count = 0 if right_charuco_ids is None else len(right_charuco_ids)
        print(f"pair={index} left_corners={left_count} right_corners={right_count}", flush=True)
        if left_charuco_ids is None or right_charuco_ids is None:
            continue
        if len(left_charuco_ids) < 6 or len(right_charuco_ids) < 6:
            continue

        all_corners_left.append(left_charuco_corners)
        all_ids_left.append(left_charuco_ids)
        all_corners_right.append(right_charuco_corners)
        all_ids_right.append(right_charuco_ids)

    if image_size is None or not all_corners_left:
        raise ValueError("No valid ChArUco pairs found for calibration.")

    print(f"valid_pairs={len(all_corners_left)} image_size={image_size}", flush=True)
    err_left, camera_matrix_left, dist_left, _, _ = _calibrate_charuco_camera(
        board,
        all_corners_left,
        all_ids_left,
        image_size,
    )
    err_right, camera_matrix_right, dist_right, _, _ = _calibrate_charuco_camera(
        board,
        all_corners_right,
        all_ids_right,
        image_size,
    )
    print(f"mono_left_error={err_left:.6f} mono_right_error={err_right:.6f}", flush=True)

    object_points = []
    image_points_left = []
    image_points_right = []
    for left_corners, left_ids, right_corners, right_ids in zip(all_corners_left, all_ids_left, all_corners_right, all_ids_right):
        common_ids = sorted(set(int(item[0]) for item in left_ids) & set(int(item[0]) for item in right_ids))
        if len(common_ids) < 6:
            continue
        board_points = []
        left_points = []
        right_points = []
        for marker_id in common_ids:
            left_index = np.where(left_ids.reshape(-1) == marker_id)[0][0]
            right_index = np.where(right_ids.reshape(-1) == marker_id)[0][0]
            board_points.append(board.getChessboardCorners()[marker_id])
            left_points.append(left_corners[left_index, 0])
            right_points.append(right_corners[right_index, 0])
        object_points.append(np.asarray(board_points, dtype=np.float32))
        image_points_left.append(np.asarray(left_points, dtype=np.float32))
        image_points_right.append(np.asarray(right_points, dtype=np.float32))

    if not object_points:
        raise ValueError("No overlapping ChArUco IDs between left/right images.")

    image_points_left_corrected = undistort_image_points(image_points_left, camera_matrix_left, dist_left)
    image_points_right_corrected = undistort_image_points(image_points_right, camera_matrix_right, dist_right)
    zero_dist_left = np.zeros_like(dist_left)
    zero_dist_right = np.zeros_like(dist_right)

    stereo_err, _, _, _, _, rotation, translation, essential, fundamental = cv2.stereoCalibrate(
        objectPoints=object_points,
        imagePoints1=image_points_left_corrected,
        imagePoints2=image_points_right_corrected,
        cameraMatrix1=camera_matrix_left,
        distCoeffs1=zero_dist_left,
        cameraMatrix2=camera_matrix_right,
        distCoeffs2=zero_dist_right,
        imageSize=image_size,
        criteria=(cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-5),
        flags=cv2.CALIB_FIX_INTRINSIC,
    )
    print(f"stereo_error={stereo_err:.6f} baseline={float(np.linalg.norm(translation)):.6f}m", flush=True)

    calibration = create_stereo_calibration(
        image_size=image_size,
        camera_matrix_left=camera_matrix_left,
        dist_coeffs_left=dist_left,
        camera_matrix_right=camera_matrix_right,
        dist_coeffs_right=dist_right,
        rotation=rotation,
        translation=translation,
        essential=essential,
        fundamental=fundamental,
        reprojection_error_left=float(err_left),
        reprojection_error_right=float(err_right),
        stereo_error=float(stereo_err),
    )
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    calibration.save(output_path)
    print(f"saved calibration={output_path}", flush=True)
    return 0


def _calibrate_charuco_camera(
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
            criteria=MONO_CALIBRATION_CRITERIA,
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
        criteria=MONO_CALIBRATION_CRITERIA,
    )


if __name__ == "__main__":
    raise SystemExit(main())
