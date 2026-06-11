from __future__ import annotations

from dataclasses import dataclass
from collections import defaultdict
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.calibration import StereoCalibrationResult, ValidationResult
from camera_calib_lab.contracts.observations import ObservationSet, ObservationView
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.registries.solvers import register_solver


@dataclass(frozen=True)
class OpenCVStereoExtrinsicsSolver:
    id: str = "stereo.opencv_extrinsics"
    name: str = "OpenCV stereo extrinsics solver"
    topology: str = "stereo"

    def solve(self, observations: ObservationSet) -> StereoCalibrationResult:
        if observations.topology != "stereo":
            raise ValueError(f"{self.id} requires stereo observations")
        pairs = matched_stereo_points(observations)
        if len(pairs) < 3:
            return StereoCalibrationResult(
                result_id=f"{observations.observation_id}:{self.id}",
                method_id=self.id,
                status=ArtifactStatus.BLOCKED,
                image_size=observations.image_size,
                rotation=None,
                translation=None,
                metrics={"stereo_rms_px": None, "accepted_pairs": len(pairs)},
                diagnostics={"reason": "at least three accepted stereo pairs are required"},
            )

        object_points = [pair[0] for pair in pairs]
        left_points = [pair[1] for pair in pairs]
        right_points = [pair[2] for pair in pairs]
        image_size = tuple(int(value) for value in observations.image_size)
        left_k = cv2.initCameraMatrix2D(object_points, left_points, image_size, 0)
        right_k = cv2.initCameraMatrix2D(object_points, right_points, image_size, 0)
        left_dist = np.zeros((5, 1), dtype=np.float64)
        right_dist = np.zeros((5, 1), dtype=np.float64)
        stereo_rms, left_k, left_dist, right_k, right_dist, rotation, translation, essential, fundamental = cv2.stereoCalibrate(
            objectPoints=object_points,
            imagePoints1=left_points,
            imagePoints2=right_points,
            cameraMatrix1=left_k,
            distCoeffs1=left_dist,
            cameraMatrix2=right_k,
            distCoeffs2=right_dist,
            imageSize=image_size,
            flags=cv2.CALIB_USE_INTRINSIC_GUESS,
        )
        epipolar_errors = epipolar_distances(left_points, right_points, fundamental)
        rectification_y_errors = rectification_y_residuals(
            left_points,
            right_points,
            image_size,
            left_k,
            left_dist,
            right_k,
            right_dist,
            rotation,
            translation,
        )
        validation = ValidationResult(
            validation_id=f"{observations.observation_id}:stereo_train",
            metrics={
                "stereo_rms_px": float(stereo_rms),
                "epipolar_rms_px": rms(epipolar_errors),
                "rectification_y_p95_px": percentile(rectification_y_errors, 95),
                "pair_count": len(pairs),
                "matched_point_count_min": min(len(points) for points in object_points),
            },
        )
        return StereoCalibrationResult(
            result_id=f"{observations.observation_id}:{self.id}",
            method_id=self.id,
            status=ArtifactStatus.READY,
            image_size=image_size,
            rotation=tuple(tuple(float(item) for item in row) for row in rotation.tolist()),
            translation=tuple(float(item) for item in translation.reshape(-1).tolist()),
            metrics={
                "stereo_rms_px": float(stereo_rms),
                "epipolar_rms_px": rms(epipolar_errors),
                "rectification_y_p95_px": percentile(rectification_y_errors, 95),
                "accepted_pairs": len(pairs),
                "matched_point_count_min": min(len(points) for points in object_points),
                "baseline_m": float(np.linalg.norm(translation)),
            },
            diagnostics={
                "left_camera_matrix": left_k.tolist(),
                "right_camera_matrix": right_k.tolist(),
                "left_dist_coeffs": left_dist.reshape(-1).tolist(),
                "right_dist_coeffs": right_dist.reshape(-1).tolist(),
                "essential": essential.tolist(),
                "fundamental": fundamental.tolist(),
                "epipolar_error_count": len(epipolar_errors),
                "rectification_y_error_count": len(rectification_y_errors),
                "matched_point_counts": [int(len(points)) for points in object_points],
            },
            validation=validation,
        )


def paired_views(observations: ObservationSet) -> list[tuple[ObservationView, ObservationView]]:
    grouped: dict[str, dict[str, ObservationView]] = defaultdict(dict)
    for view in observations.accepted_views():
        grouped[view.view_id][view.camera_id] = view
    pairs = []
    for by_camera in grouped.values():
        left = by_camera.get("left")
        right = by_camera.get("right")
        if left is not None and right is not None:
            pairs.append((left, right))
    return pairs


def matched_stereo_points(observations: ObservationSet) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    matched = []
    for left, right in paired_views(observations):
        points = match_view_points(left, right)
        if points is not None:
            matched.append(points)
    return matched


def match_view_points(left: ObservationView, right: ObservationView) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    left_object = np.asarray(left.object_points, dtype=np.float32).reshape(-1, 3)
    left_image = np.asarray(left.image_points, dtype=np.float32).reshape(-1, 2)
    right_image = np.asarray(right.image_points, dtype=np.float32).reshape(-1, 2)
    if left.ids and right.ids:
        left_by_id = {int(marker_id): index for index, marker_id in enumerate(left.ids)}
        right_by_id = {int(marker_id): index for index, marker_id in enumerate(right.ids)}
        common_ids = sorted(set(left_by_id).intersection(right_by_id))
        if len(common_ids) < 4:
            return None
        left_indices = [left_by_id[marker_id] for marker_id in common_ids]
        right_indices = [right_by_id[marker_id] for marker_id in common_ids]
        return left_object[left_indices], left_image[left_indices], right_image[right_indices]
    if len(left_object) != len(left_image) or len(left_image) != len(right_image) or len(left_object) < 4:
        return None
    return left_object, left_image, right_image


def epipolar_distances(left_points: list[np.ndarray], right_points: list[np.ndarray], fundamental: np.ndarray) -> list[float]:
    errors: list[float] = []
    for left, right in zip(left_points, right_points):
        left_2d = np.asarray(left, dtype=np.float32).reshape(-1, 1, 2)
        right_2d = np.asarray(right, dtype=np.float32).reshape(-1, 1, 2)
        right_lines = cv2.computeCorrespondEpilines(left_2d, 1, fundamental).reshape(-1, 3)
        left_lines = cv2.computeCorrespondEpilines(right_2d, 2, fundamental).reshape(-1, 3)
        errors.extend(point_line_distances(np.asarray(right, dtype=np.float64), right_lines))
        errors.extend(point_line_distances(np.asarray(left, dtype=np.float64), left_lines))
    return errors


def point_line_distances(points: np.ndarray, lines: np.ndarray) -> list[float]:
    distances = []
    for point, line in zip(points.reshape(-1, 2), lines.reshape(-1, 3)):
        a, b, c = (float(value) for value in line)
        denominator = float(np.hypot(a, b))
        if denominator <= 1e-12:
            continue
        distances.append(abs(a * float(point[0]) + b * float(point[1]) + c) / denominator)
    return distances


def rectification_y_residuals(
    left_points: list[np.ndarray],
    right_points: list[np.ndarray],
    image_size: tuple[int, int],
    left_k: np.ndarray,
    left_dist: np.ndarray,
    right_k: np.ndarray,
    right_dist: np.ndarray,
    rotation: np.ndarray,
    translation: np.ndarray,
) -> list[float]:
    r1, r2, p1, p2, _q, _roi1, _roi2 = cv2.stereoRectify(
        cameraMatrix1=left_k,
        distCoeffs1=left_dist,
        cameraMatrix2=right_k,
        distCoeffs2=right_dist,
        imageSize=image_size,
        R=rotation,
        T=translation,
    )
    residuals: list[float] = []
    for left, right in zip(left_points, right_points):
        rect_left = cv2.undistortPoints(np.asarray(left, dtype=np.float32).reshape(-1, 1, 2), left_k, left_dist, R=r1, P=p1)
        rect_right = cv2.undistortPoints(np.asarray(right, dtype=np.float32).reshape(-1, 1, 2), right_k, right_dist, R=r2, P=p2)
        delta_y = rect_left.reshape(-1, 2)[:, 1] - rect_right.reshape(-1, 2)[:, 1]
        residuals.extend(abs(float(value)) for value in delta_y)
    return residuals


def rms(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.sqrt(np.mean(np.square(values))))


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    return float(np.percentile(np.asarray(values, dtype=np.float64), q))


register_solver(OpenCVStereoExtrinsicsSolver())
