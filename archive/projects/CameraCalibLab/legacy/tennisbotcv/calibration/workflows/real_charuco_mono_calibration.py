#!/usr/bin/env python3

from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path

import cv2
import numpy as np

from tennisbotcv.calibration.models import (
    CharucoBoardSummary,
    CharucoMonoCalibrationReport,
    CharucoMonoDetectionSummary,
    CharucoMonoSource,
    utc_now_iso,
)


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
CALIBRATION_CRITERIA = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-9)


def main() -> int:
    return run_mono_charuco_calibration(parse_args())


def run_mono_charuco_calibration(args: argparse.Namespace) -> int:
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
    detection_image_size: tuple[int, int] | None = None
    detection_to_output_scale: tuple[float, float] | None = None
    used_paths: list[Path] = []
    all_corners: list[np.ndarray] = []
    all_ids: list[np.ndarray] = []
    per_image: list[dict[str, object]] = []
    annotate_dir = Path(args.annotate_dir) if args.annotate_dir else None
    if annotate_dir is not None:
        annotate_dir.mkdir(parents=True, exist_ok=True)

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

        detection_image = resize_for_detection(image, args.detect_width)
        current_detection_size = (detection_image.shape[1], detection_image.shape[0])
        current_scale = (
            current_size[0] / current_detection_size[0],
            current_size[1] / current_detection_size[1],
        )
        if detection_image_size is None:
            detection_image_size = current_detection_size
            detection_to_output_scale = current_scale
        elif current_detection_size != detection_image_size:
            per_image.append(
                {
                    "file": path.name,
                    "status": "skipped_detection_size_mismatch",
                    "corners": 0,
                    "detection_image_size": list(current_detection_size),
                }
            )
            continue

        corners, ids, marker_corners, marker_ids = detector.detectBoard(detection_image)
        count = 0 if ids is None else int(len(ids))
        if ids is None or corners is None or count < args.min_corners:
            per_image.append({"file": path.name, "status": "skipped_few_corners", "corners": count})
            if annotate_dir is not None:
                write_annotated_image(
                    annotate_dir,
                    path,
                    image,
                    corners,
                    ids,
                    marker_corners,
                    marker_ids,
                    current_scale,
                    args.annotate_width,
                    "skipped",
                )
            continue

        used_paths.append(path)
        all_corners.append(corners)
        all_ids.append(ids)
        per_image.append({"file": path.name, "status": "used", "corners": count})
        if annotate_dir is not None:
            write_annotated_image(
                annotate_dir,
                path,
                image,
                corners,
                ids,
                marker_corners,
                marker_ids,
                current_scale,
                args.annotate_width,
                "used",
            )
        print(f"{path.name}: corners={count}", flush=True)

    if image_size is None:
        raise ValueError("No readable images found.")
    if detection_image_size is None or detection_to_output_scale is None:
        raise ValueError("No readable detection images found.")
    if len(all_corners) < args.min_images:
        raise ValueError(f"Need at least {args.min_images} valid images, got {len(all_corners)}.")

    calibration_error, camera_matrix_detection, dist_coeffs, rvecs, tvecs = calibrate_charuco_camera(
        board,
        all_corners,
        all_ids,
        detection_image_size,
    )
    detection_reprojection_error, detection_view_errors = compute_reprojection_errors(
        board,
        all_corners,
        all_ids,
        camera_matrix_detection,
        dist_coeffs,
        rvecs,
        tvecs,
    )
    output_corners = [
        scale_charuco_corners(corners, detection_to_output_scale)
        for corners in all_corners
    ]
    camera_matrix_output = scale_camera_matrix(camera_matrix_detection, detection_to_output_scale)
    output_reprojection_error, output_view_errors = compute_reprojection_errors(
        board,
        output_corners,
        all_ids,
        camera_matrix_output,
        dist_coeffs,
        rvecs,
        tvecs,
    )
    fill_view_errors(per_image, used_paths, output_view_errors, "reprojection_error_px")
    fill_view_errors(per_image, used_paths, detection_view_errors, "detection_reprojection_error_px")
    if annotate_dir is not None:
        write_annotation_index(
            annotate_dir,
            args.camera,
            image_size,
            detection_image_size,
            per_image,
        )

    output = CharucoMonoCalibrationReport(
        camera=args.camera,
        model="charuco_mono_intrinsics",
        created_at=utc_now_iso(),
        source=CharucoMonoSource(
            ssh_path=args.ssh_path,
            local_image_dir=str(image_dir),
            selection=args.selection,
        ),
        detection=CharucoMonoDetectionSummary(
            detect_width=args.detect_width,
            image_size=list(detection_image_size),
            scale_x_to_image=detection_to_output_scale[0],
            scale_y_to_image=detection_to_output_scale[1],
            opencv_reprojection_error_px=float(calibration_error),
            reprojection_error_px=float(detection_reprojection_error),
        ),
        board=CharucoBoardSummary(
            squares_x=args.squares_x,
            squares_y=args.squares_y,
            dictionary=args.dictionary,
            square_length_m=args.square_length,
            marker_length_m=args.marker_length,
            measured_square_length_mm=args.measured_square_length_mm,
        ),
        image_size=list(image_size),
        image_count=len(paths),
        valid_image_count=len(all_corners),
        reprojection_error=float(output_reprojection_error),
        camera_matrix=camera_matrix_output.tolist(),
        camera_matrix_detection=camera_matrix_detection.tolist(),
        dist_coeffs=dist_coeffs.tolist(),
        per_image=per_image,
    )

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output.to_json_dict(), indent=2), encoding="utf-8")
    print(
        f"valid_images={len(all_corners)}/{len(paths)} image_size={image_size} "
        f"detection_image_size={detection_image_size}",
        flush=True,
    )
    print(f"detection_reprojection_error={float(detection_reprojection_error):.6f}px", flush=True)
    print(f"reprojection_error={float(output_reprojection_error):.6f}px", flush=True)
    if annotate_dir is not None:
        print(f"annotations={annotate_dir}", flush=True)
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
    parser.add_argument(
        "--detect-width",
        type=int,
        default=0,
        help="Resize images to this width for ChArUco detection/calibration, then scale intrinsics back to input size.",
    )
    parser.add_argument("--annotate-dir", default="", help="Optional directory for detected-corner preview images.")
    parser.add_argument(
        "--annotate-width",
        type=int,
        default=1280,
        help="Preview image width for --annotate-dir; use 0 to keep full input resolution.",
    )
    return parser.parse_args()


def resize_for_detection(image: np.ndarray, detect_width: int) -> np.ndarray:
    if detect_width <= 0 or image.shape[1] == detect_width:
        return image
    if detect_width < 16:
        raise ValueError("--detect-width must be at least 16 pixels.")
    scale = detect_width / image.shape[1]
    detect_height = max(1, int(round(image.shape[0] * scale)))
    return cv2.resize(image, (detect_width, detect_height), interpolation=cv2.INTER_AREA)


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
            criteria=CALIBRATION_CRITERIA,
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
        criteria=CALIBRATION_CRITERIA,
    )


def scale_camera_matrix(camera_matrix: np.ndarray, scale: tuple[float, float]) -> np.ndarray:
    scale_x, scale_y = scale
    scaled = camera_matrix.copy()
    scaled[0, 0] *= scale_x
    scaled[0, 2] *= scale_x
    scaled[1, 1] *= scale_y
    scaled[1, 2] *= scale_y
    return scaled


def scale_charuco_corners(corners: np.ndarray, scale: tuple[float, float]) -> np.ndarray:
    scale_x, scale_y = scale
    scaled = corners.copy().astype(np.float32)
    scaled[..., 0] *= scale_x
    scaled[..., 1] *= scale_y
    return scaled


def scale_marker_corners(
    marker_corners: tuple[np.ndarray, ...] | list[np.ndarray] | None,
    scale: tuple[float, float],
) -> list[np.ndarray] | None:
    if marker_corners is None:
        return None
    return [scale_charuco_corners(corners, scale) for corners in marker_corners]


def compute_reprojection_errors(
    board: cv2.aruco.CharucoBoard,
    charuco_corners: list[np.ndarray],
    charuco_ids: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: tuple[np.ndarray, ...],
    tvecs: tuple[np.ndarray, ...],
) -> tuple[float, list[float]]:
    errors: list[float] = []
    total_sq_error = 0.0
    total_points = 0
    chessboard_corners = board.getChessboardCorners()
    for corners, ids, rvec, tvec in zip(charuco_corners, charuco_ids, rvecs, tvecs):
        ids_flat = ids.reshape(-1)
        object_points = np.asarray([chessboard_corners[int(marker_id)] for marker_id in ids_flat], dtype=np.float32)
        image_points = corners.reshape(-1, 2).astype(np.float32)
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        projected = projected.reshape(-1, 2)
        diff = projected - image_points
        sq_errors = np.sum(diff * diff, axis=1)
        errors.append(float(np.sqrt(np.mean(sq_errors))))
        total_sq_error += float(np.sum(sq_errors))
        total_points += int(len(sq_errors))
    if total_points == 0:
        raise ValueError("No points available for reprojection error calculation.")
    return float(np.sqrt(total_sq_error / total_points)), errors


def fill_view_errors(
    per_image: list[dict[str, object]],
    used_paths: list[Path],
    view_errors: list[float],
    key: str,
) -> None:
    errors_by_name = {path.name: error for path, error in zip(used_paths, view_errors)}
    for row in per_image:
        error = errors_by_name.get(str(row["file"]))
        if error is not None:
            row[key] = error


def write_annotated_image(
    output_dir: Path,
    source_path: Path,
    image: np.ndarray,
    corners: np.ndarray | None,
    ids: np.ndarray | None,
    marker_corners: tuple[np.ndarray, ...] | list[np.ndarray] | None,
    marker_ids: np.ndarray | None,
    scale: tuple[float, float],
    annotate_width: int,
    status: str,
) -> None:
    annotated = image.copy()
    scaled_marker_corners = scale_marker_corners(marker_corners, scale)
    if scaled_marker_corners is not None and marker_ids is not None:
        cv2.aruco.drawDetectedMarkers(annotated, scaled_marker_corners, marker_ids)
    if corners is not None and ids is not None:
        cv2.aruco.drawDetectedCornersCharuco(annotated, scale_charuco_corners(corners, scale), ids)
    count = 0 if ids is None else int(len(ids))
    label = f"{source_path.name} status={status} corners={count}"
    cv2.rectangle(annotated, (0, 0), (min(annotated.shape[1], 1400), 48), (0, 0, 0), -1)
    cv2.putText(
        annotated,
        label,
        (12, 32),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.85,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    if annotate_width > 0 and annotated.shape[1] != annotate_width:
        ratio = annotate_width / annotated.shape[1]
        annotate_height = max(1, int(round(annotated.shape[0] * ratio)))
        annotated = cv2.resize(annotated, (annotate_width, annotate_height), interpolation=cv2.INTER_AREA)
    output_path = output_dir / source_path.name
    if not cv2.imwrite(str(output_path), annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 90]):
        raise RuntimeError(f"Failed to write annotation preview: {output_path}")


def write_annotation_index(
    output_dir: Path,
    camera: str,
    image_size: tuple[int, int],
    detection_image_size: tuple[int, int],
    per_image: list[dict[str, object]],
) -> None:
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(per_image, indent=2), encoding="utf-8")
    rows = []
    for row in per_image:
        name = str(row["file"])
        status = str(row["status"])
        corners = int(row["corners"])
        error = row.get("reprojection_error_px")
        error_text = "" if error is None else f"{float(error):.3f}px"
        rows.append(
            "<figure>"
            f'<a href="{escape(name)}"><img src="{escape(name)}" alt="{escape(name)}"></a>'
            f"<figcaption>{escape(status)} | corners={corners} | {escape(error_text)} | {escape(name)}</figcaption>"
            "</figure>"
        )
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(camera)} ChArUco annotations</title>
  <style>
    body {{ margin: 0; font-family: sans-serif; background: #f7f7f4; color: #171717; }}
    header {{ position: sticky; top: 0; background: #fff; border-bottom: 1px solid #ddd; padding: 12px 16px; }}
    main {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 12px; padding: 12px; }}
    figure {{ margin: 0; background: #fff; border: 1px solid #ddd; }}
    img {{ width: 100%; display: block; }}
    figcaption {{ padding: 8px 10px; font-size: 13px; line-height: 1.35; }}
  </style>
</head>
<body>
  <header>
    <strong>{escape(camera)} ChArUco annotations</strong>
    <span> image={image_size[0]}x{image_size[1]} detection={detection_image_size[0]}x{detection_image_size[1]}</span>
  </header>
  <main>
    {''.join(rows)}
  </main>
</body>
</html>
"""
    (output_dir / "index.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
