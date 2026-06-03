from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

try:
    from board.backend.config import CharucoConfig
    from board.backend.models import CalibrationImageSample, CalibrationImagesResponse, CalibrationPairSample
except ModuleNotFoundError:
    from config import CharucoConfig
    from models import CalibrationImageSample, CalibrationImagesResponse, CalibrationPairSample


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def analyze_calibration_images(
    calibration_dir: Path,
    camera_names: tuple[str, ...],
    cfg: CharucoConfig,
) -> CalibrationImagesResponse:
    board, detector = _charuco_detector(cfg)
    samples_by_camera: dict[str, list[CalibrationImageSample]] = {}
    messages: list[str] = []

    for camera_name in camera_names:
        samples = _detect_camera_samples(calibration_dir, camera_name, detector, cfg)
        _attach_reprojection_errors(samples, board, cfg, messages)
        samples_by_camera[camera_name] = samples

    pairs_by_name: dict[str, dict[str, CalibrationImageSample]] = defaultdict(dict)
    for camera_name, samples in samples_by_camera.items():
        for sample in samples:
            pairs_by_name[sample.filename][camera_name] = sample

    pairs = [
        CalibrationPairSample(
            filename=filename,
            cameras=[camera_samples[name] for name in camera_names if name in camera_samples],
        )
        for filename, camera_samples in sorted(pairs_by_name.items())
    ]

    return CalibrationImagesResponse(
        calibration_dir=str(calibration_dir),
        cameras=list(camera_names),
        pairs=pairs,
        message="; ".join(messages) if messages else "",
    )


def delete_calibration_image(calibration_dir: Path, camera_name: str, filename: str, camera_names: tuple[str, ...]) -> Path:
    if camera_name not in camera_names:
        raise ValueError(f"Unknown camera: {camera_name}")
    if Path(filename).name != filename:
        raise ValueError("Invalid calibration image filename")
    path = calibration_dir / camera_name / filename
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        raise ValueError("Unsupported calibration image suffix")
    if not path.exists():
        raise FileNotFoundError(path)
    path.unlink()
    return path


def calibration_image_path(calibration_dir: Path, camera_name: str, filename: str, camera_names: tuple[str, ...]) -> Path:
    if camera_name not in camera_names:
        raise ValueError(f"Unknown camera: {camera_name}")
    if Path(filename).name != filename:
        raise ValueError("Invalid calibration image filename")
    path = calibration_dir / camera_name / filename
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        raise ValueError("Unsupported calibration image suffix")
    if not path.exists():
        raise FileNotFoundError(path)
    return path


def _charuco_detector(cfg: CharucoConfig) -> tuple[cv2.aruco.CharucoBoard, cv2.aruco.CharucoDetector]:
    dictionary_id = getattr(cv2.aruco, cfg.dictionary)
    dictionary = cv2.aruco.getPredefinedDictionary(dictionary_id)
    board = cv2.aruco.CharucoBoard(
        (cfg.squares_x, cfg.squares_y),
        cfg.square_length,
        cfg.marker_length,
        dictionary,
    )
    return board, cv2.aruco.CharucoDetector(board)


def _detect_camera_samples(
    calibration_dir: Path,
    camera_name: str,
    detector: cv2.aruco.CharucoDetector,
    cfg: CharucoConfig,
) -> list[CalibrationImageSample]:
    camera_dir = calibration_dir / camera_name
    paths = sorted(path for path in camera_dir.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES) if camera_dir.exists() else []
    samples: list[CalibrationImageSample] = []

    for path in paths:
        image = cv2.imread(str(path))
        if image is None:
            samples.append(
                CalibrationImageSample(
                    camera=camera_name,
                    filename=path.name,
                    path=str(path),
                    corners=0,
                    usable=False,
                    outlier=True,
                    message="无法读取图片",
                )
            )
            continue

        corners, ids, _, _ = detector.detectBoard(image)
        corner_count = 0 if ids is None else len(ids)
        sample = CalibrationImageSample(
            camera=camera_name,
            filename=path.name,
            path=str(path),
            image_url=f"/api/calibration/images/{camera_name}/{path.name}/file",
            corners=corner_count,
            usable=corner_count >= cfg.min_points,
            message="角点不足" if corner_count < cfg.min_points else "",
        )
        sample._corners = corners
        sample._ids = ids
        sample._image_size = (image.shape[1], image.shape[0])
        samples.append(sample)

    return samples


def _attach_reprojection_errors(
    samples: list[CalibrationImageSample],
    board: cv2.aruco.CharucoBoard,
    cfg: CharucoConfig,
    messages: list[str],
) -> None:
    valid = [sample for sample in samples if sample._ids is not None and sample._corners is not None and sample.corners >= cfg.min_points]
    if len(valid) < 3:
        for sample in valid:
            sample.message = sample.message or "单目标定样本不足"
        return

    try:
        error, camera_matrix, dist_coeffs, rvecs, tvecs = cv2.aruco.calibrateCameraCharuco(
            charucoCorners=[sample._corners for sample in valid],
            charucoIds=[sample._ids for sample in valid],
            board=board,
            imageSize=valid[0]._image_size,
            cameraMatrix=None,
            distCoeffs=None,
        )
    except cv2.error as exc:
        messages.append(f"{valid[0].camera} 单目标定失败: {exc.err}")
        return

    errors = []
    board_points = board.getChessboardCorners()
    for sample, rvec, tvec in zip(valid, rvecs, tvecs):
        ids = sample._ids.reshape(-1)
        object_points = np.asarray([board_points[int(point_id)] for point_id in ids], dtype=np.float32)
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        detected = sample._corners.reshape(-1, 2)
        rms = float(np.sqrt(np.mean(np.sum((projected.reshape(-1, 2) - detected) ** 2, axis=1))))
        sample.reprojection_error_px = rms
        errors.append(rms)

    threshold = _outlier_threshold(errors)
    for sample in valid:
        sample.outlier = sample.reprojection_error_px is not None and sample.reprojection_error_px > threshold
        sample.usable = sample.usable and not sample.outlier
        if sample.outlier:
            sample.message = "重投影误差异常"
        elif sample.reprojection_error_px is not None:
            sample.message = "可用于单目标定"

    messages.append(f"{valid[0].camera} mono_error={error:.4f}px")


def _outlier_threshold(errors: list[float]) -> float:
    if not errors:
        return 2.5
    values = np.asarray(errors, dtype=np.float64)
    if len(values) < 4:
        return max(2.5, float(np.mean(values) * 2.0))
    return max(2.5, float(np.mean(values) + 2.0 * np.std(values)))
