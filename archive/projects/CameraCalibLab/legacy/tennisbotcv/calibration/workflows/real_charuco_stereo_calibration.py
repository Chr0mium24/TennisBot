#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from tennisbotcv.calibration.models import (
    CharucoStereoDetectionSummary,
    CharucoStereoIntrinsicsSource,
    CharucoStereoMetadata,
    utc_now_iso,
)
from tennisbotcv.stereo_calib import create_stereo_calibration

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
MONO_CALIBRATION_CRITERIA = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-9)
STEREO_CALIBRATION_CRITERIA = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-5)


def main() -> int:
    return run_stereo_charuco_calibration(parse_args())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Calibrate a stereo rig from paired ChArUco images")
    parser.add_argument("--left-dir", required=True)
    parser.add_argument("--right-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--left-intrinsics", default="")
    parser.add_argument("--right-intrinsics", default="")
    parser.add_argument("--squares-x", type=int, default=7)
    parser.add_argument("--squares-y", type=int, default=5)
    parser.add_argument("--square-length", type=float, default=0.04)
    parser.add_argument("--marker-length", type=float, default=0.03)
    parser.add_argument("--dictionary", default="DICT_4X4_50")
    parser.add_argument("--min-corners", type=int, default=6)
    parser.add_argument("--min-pairs", type=int, default=3)
    parser.add_argument(
        "--detect-width",
        type=int,
        default=0,
        help="Resize images to this width for ChArUco detection, then scale points back to input size.",
    )
    return parser.parse_args()


def run_stereo_charuco_calibration(args: argparse.Namespace) -> int:
    if bool(args.left_intrinsics) != bool(args.right_intrinsics):
        raise ValueError("--left-intrinsics and --right-intrinsics must be passed together")

    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, args.dictionary))
    board = cv2.aruco.CharucoBoard((args.squares_x, args.squares_y), args.square_length, args.marker_length, dictionary)
    detector = cv2.aruco.CharucoDetector(board)

    left_paths = sorted([path for path in Path(args.left_dir).iterdir() if path.suffix.lower() in IMAGE_SUFFIXES])
    right_paths = sorted([path for path in Path(args.right_dir).iterdir() if path.suffix.lower() in IMAGE_SUFFIXES])
    if len(left_paths) != len(right_paths):
        raise ValueError("Left/right calibration image counts must match.")
    if not left_paths:
        raise ValueError("No calibration images found.")

    all_corners_left = []
    all_ids_left = []
    all_corners_right = []
    all_ids_right = []
    per_pair: list[dict[str, object]] = []
    image_size: tuple[int, int] | None = None
    detection_image_size: tuple[int, int] | None = None

    for index, (left_path, right_path) in enumerate(zip(left_paths, right_paths), start=1):
        left_key = stereo_pair_key(left_path)
        right_key = stereo_pair_key(right_path)
        if left_key != right_key:
            raise ValueError(f"Left/right pair mismatch: {left_path.name} vs {right_path.name}")
        left_image = cv2.imread(str(left_path))
        right_image = cv2.imread(str(right_path))
        if left_image is None or right_image is None:
            per_pair.append(
                {
                    "index": index,
                    "left_file": left_path.name,
                    "right_file": right_path.name,
                    "status": "unreadable",
                }
            )
            print(f"skip pair {index}: unreadable images", flush=True)
            continue
        current_size = (left_image.shape[1], left_image.shape[0])
        right_size = (right_image.shape[1], right_image.shape[0])
        if current_size != right_size:
            per_pair.append(
                {
                    "index": index,
                    "left_file": left_path.name,
                    "right_file": right_path.name,
                    "status": "skipped_size_mismatch",
                    "left_image_size": list(current_size),
                    "right_image_size": list(right_size),
                }
            )
            print(f"skip pair {index}: left/right size mismatch", flush=True)
            continue
        if image_size is None:
            image_size = current_size
        elif current_size != image_size:
            per_pair.append(
                {
                    "index": index,
                    "left_file": left_path.name,
                    "right_file": right_path.name,
                    "status": "skipped_size_mismatch",
                    "image_size": list(current_size),
                }
            )
            print(f"skip pair {index}: image size mismatch", flush=True)
            continue

        left_detection_image = resize_for_detection(left_image, args.detect_width)
        right_detection_image = resize_for_detection(right_image, args.detect_width)
        current_detection_size = (left_detection_image.shape[1], left_detection_image.shape[0])
        right_detection_size = (right_detection_image.shape[1], right_detection_image.shape[0])
        if current_detection_size != right_detection_size:
            raise ValueError(f"Left/right detection size mismatch in pair {index}.")
        current_scale = (
            current_size[0] / current_detection_size[0],
            current_size[1] / current_detection_size[1],
        )
        if detection_image_size is None:
            detection_image_size = current_detection_size
        elif current_detection_size != detection_image_size:
            raise ValueError(f"Detection size mismatch in pair {index}.")

        left_charuco_corners, left_charuco_ids, _, _ = detector.detectBoard(left_detection_image)
        right_charuco_corners, right_charuco_ids, _, _ = detector.detectBoard(right_detection_image)
        left_count = 0 if left_charuco_ids is None else len(left_charuco_ids)
        right_count = 0 if right_charuco_ids is None else len(right_charuco_ids)
        print(f"pair={index} left_corners={left_count} right_corners={right_count}", flush=True)
        if left_charuco_ids is None or right_charuco_ids is None:
            per_pair.append(
                {
                    "index": index,
                    "left_file": left_path.name,
                    "right_file": right_path.name,
                    "status": "skipped_no_corners",
                    "left_corners": left_count,
                    "right_corners": right_count,
                }
            )
            continue
        if len(left_charuco_ids) < args.min_corners or len(right_charuco_ids) < args.min_corners:
            per_pair.append(
                {
                    "index": index,
                    "left_file": left_path.name,
                    "right_file": right_path.name,
                    "status": "skipped_few_corners",
                    "left_corners": left_count,
                    "right_corners": right_count,
                }
            )
            continue

        left_scaled = scale_charuco_corners(left_charuco_corners, current_scale)
        right_scaled = scale_charuco_corners(right_charuco_corners, current_scale)
        common_ids = common_charuco_ids(left_charuco_ids, right_charuco_ids)
        if len(common_ids) < args.min_corners:
            per_pair.append(
                {
                    "index": index,
                    "left_file": left_path.name,
                    "right_file": right_path.name,
                    "status": "skipped_few_common_corners",
                    "left_corners": left_count,
                    "right_corners": right_count,
                    "common_corners": len(common_ids),
                }
            )
            continue

        all_corners_left.append(left_scaled)
        all_ids_left.append(left_charuco_ids)
        all_corners_right.append(right_scaled)
        all_ids_right.append(right_charuco_ids)
        per_pair.append(
            {
                "index": index,
                "left_file": left_path.name,
                "right_file": right_path.name,
                "status": "used",
                "left_corners": left_count,
                "right_corners": right_count,
                "common_corners": len(common_ids),
            }
        )

    if image_size is None or not all_corners_left:
        raise ValueError("No valid ChArUco pairs found for calibration.")
    if detection_image_size is None:
        raise ValueError("No readable detection images found.")
    if len(all_corners_left) < args.min_pairs:
        raise ValueError(f"Need at least {args.min_pairs} valid pairs, got {len(all_corners_left)}.")

    print(f"valid_pairs={len(all_corners_left)}/{len(left_paths)} image_size={image_size}", flush=True)
    print(f"detection_image_size={detection_image_size}", flush=True)
    if args.left_intrinsics:
        left_intrinsics = load_mono_intrinsics(Path(args.left_intrinsics), image_size)
        right_intrinsics = load_mono_intrinsics(Path(args.right_intrinsics), image_size)
        camera_matrix_left = left_intrinsics["camera_matrix"]
        dist_left = left_intrinsics["dist_coeffs"]
        camera_matrix_right = right_intrinsics["camera_matrix"]
        dist_right = right_intrinsics["dist_coeffs"]
        err_left = float(left_intrinsics["reprojection_error"])
        err_right = float(right_intrinsics["reprojection_error"])
        intrinsics_source = CharucoStereoIntrinsicsSource(
            mode="fixed",
            left_path=args.left_intrinsics,
            right_path=args.right_intrinsics,
        )
        print(f"fixed_left_intrinsics_error={err_left:.6f}", flush=True)
        print(f"fixed_right_intrinsics_error={err_right:.6f}", flush=True)
    else:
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
        intrinsics_source = CharucoStereoIntrinsicsSource(mode="estimated_from_stereo_pairs")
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

    stereo_err, _, _, _, _, rotation, translation, essential, fundamental = cv2.stereoCalibrate(
        objectPoints=object_points,
        imagePoints1=image_points_left,
        imagePoints2=image_points_right,
        cameraMatrix1=camera_matrix_left,
        distCoeffs1=dist_left,
        cameraMatrix2=camera_matrix_right,
        distCoeffs2=dist_right,
        imageSize=image_size,
        criteria=STEREO_CALIBRATION_CRITERIA,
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
    output = json.loads(output_path.read_text(encoding="utf-8"))
    output["charuco_stereo"] = CharucoStereoMetadata(
        created_at=utc_now_iso(),
        left_dir=args.left_dir,
        right_dir=args.right_dir,
        intrinsics=intrinsics_source,
        detection=CharucoStereoDetectionSummary(
            detect_width=args.detect_width,
            image_size=list(detection_image_size),
            scaled_to_image_size=True,
        ),
        valid_pair_count=len(all_corners_left),
        pair_count=len(left_paths),
        per_pair=per_pair,
    ).to_json_dict()
    output_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"saved calibration={output_path}", flush=True)
    return 0


def stereo_pair_key(path: Path) -> str:
    stem = path.stem
    marker = "_stereo_"
    if marker in stem:
        return stem.split(marker, 1)[1]
    return stem


def common_charuco_ids(left_ids: np.ndarray, right_ids: np.ndarray) -> list[int]:
    return sorted(set(int(item) for item in left_ids.reshape(-1)) & set(int(item) for item in right_ids.reshape(-1)))


def resize_for_detection(image: np.ndarray, detect_width: int) -> np.ndarray:
    if detect_width <= 0 or image.shape[1] == detect_width:
        return image
    if detect_width < 16:
        raise ValueError("--detect-width must be at least 16 pixels.")
    scale = detect_width / image.shape[1]
    detect_height = max(1, int(round(image.shape[0] * scale)))
    return cv2.resize(image, (detect_width, detect_height), interpolation=cv2.INTER_AREA)


def scale_charuco_corners(corners: np.ndarray, scale: tuple[float, float]) -> np.ndarray:
    scale_x, scale_y = scale
    scaled = corners.copy().astype(np.float32)
    scaled[..., 0] *= scale_x
    scaled[..., 1] *= scale_y
    return scaled


def load_mono_intrinsics(path: Path, expected_image_size: tuple[int, int]) -> dict[str, np.ndarray | float]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    image_size = tuple(int(value) for value in payload["image_size"])
    if image_size != expected_image_size:
        raise ValueError(f"{path} image_size={image_size} does not match stereo image_size={expected_image_size}.")
    return {
        "camera_matrix": np.asarray(payload["camera_matrix"], dtype=np.float64),
        "dist_coeffs": np.asarray(payload["dist_coeffs"], dtype=np.float64),
        "reprojection_error": float(payload.get("reprojection_error", 0.0)),
    }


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
