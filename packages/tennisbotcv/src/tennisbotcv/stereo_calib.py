from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

import cv2
import numpy as np


def _as_array(payload: list[list[float]] | list[float]) -> np.ndarray:
    return np.array(payload, dtype=np.float64)


@dataclass
class StereoCalibration:
    image_size: tuple[int, int]
    camera_matrix_left: np.ndarray
    dist_coeffs_left: np.ndarray
    camera_matrix_right: np.ndarray
    dist_coeffs_right: np.ndarray
    rotation: np.ndarray
    translation: np.ndarray
    essential: np.ndarray
    fundamental: np.ndarray
    rectify_left: np.ndarray
    rectify_right: np.ndarray
    projection_left: np.ndarray
    projection_right: np.ndarray
    disparity_to_depth: np.ndarray
    roi_left: tuple[int, int, int, int]
    roi_right: tuple[int, int, int, int]
    reprojection_error_left: float = 0.0
    reprojection_error_right: float = 0.0
    stereo_error: float = 0.0

    @classmethod
    def load(cls, path: Path) -> "StereoCalibration":
        payload = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            image_size=tuple(int(value) for value in payload["image_size"]),
            camera_matrix_left=_as_array(payload["camera_matrix_left"]),
            dist_coeffs_left=_as_array(payload["dist_coeffs_left"]),
            camera_matrix_right=_as_array(payload["camera_matrix_right"]),
            dist_coeffs_right=_as_array(payload["dist_coeffs_right"]),
            rotation=_as_array(payload["rotation"]),
            translation=_as_array(payload["translation"]),
            essential=_as_array(payload["essential"]),
            fundamental=_as_array(payload["fundamental"]),
            rectify_left=_as_array(payload["rectify_left"]),
            rectify_right=_as_array(payload["rectify_right"]),
            projection_left=_as_array(payload["projection_left"]),
            projection_right=_as_array(payload["projection_right"]),
            disparity_to_depth=_as_array(payload["disparity_to_depth"]),
            roi_left=tuple(int(value) for value in payload["roi_left"]),
            roi_right=tuple(int(value) for value in payload["roi_right"]),
            reprojection_error_left=float(payload.get("reprojection_error_left", 0.0)),
            reprojection_error_right=float(payload.get("reprojection_error_right", 0.0)),
            stereo_error=float(payload.get("stereo_error", 0.0)),
        )

    def save(self, path: Path) -> None:
        payload = {
            "image_size": list(self.image_size),
            "camera_matrix_left": self.camera_matrix_left.tolist(),
            "dist_coeffs_left": self.dist_coeffs_left.tolist(),
            "camera_matrix_right": self.camera_matrix_right.tolist(),
            "dist_coeffs_right": self.dist_coeffs_right.tolist(),
            "rotation": self.rotation.tolist(),
            "translation": self.translation.tolist(),
            "essential": self.essential.tolist(),
            "fundamental": self.fundamental.tolist(),
            "rectify_left": self.rectify_left.tolist(),
            "rectify_right": self.rectify_right.tolist(),
            "projection_left": self.projection_left.tolist(),
            "projection_right": self.projection_right.tolist(),
            "disparity_to_depth": self.disparity_to_depth.tolist(),
            "roi_left": list(self.roi_left),
            "roi_right": list(self.roi_right),
            "reprojection_error_left": self.reprojection_error_left,
            "reprojection_error_right": self.reprojection_error_right,
            "stereo_error": self.stereo_error,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def build_rectify_maps(self) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        width, height = self.image_size
        left_map_x, left_map_y = cv2.initUndistortRectifyMap(
            self.camera_matrix_left,
            self.dist_coeffs_left,
            self.rectify_left,
            self.projection_left,
            (width, height),
            cv2.CV_32FC1,
        )
        right_map_x, right_map_y = cv2.initUndistortRectifyMap(
            self.camera_matrix_right,
            self.dist_coeffs_right,
            self.rectify_right,
            self.projection_right,
            (width, height),
            cv2.CV_32FC1,
        )
        return left_map_x, left_map_y, right_map_x, right_map_y

    def rectify_pair(self, left: np.ndarray, right: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        left_map_x, left_map_y, right_map_x, right_map_y = self.build_rectify_maps()
        return (
            cv2.remap(left, left_map_x, left_map_y, cv2.INTER_LINEAR),
            cv2.remap(right, right_map_x, right_map_y, cv2.INTER_LINEAR),
        )


def create_stereo_calibration(
    image_size: tuple[int, int],
    camera_matrix_left: np.ndarray,
    dist_coeffs_left: np.ndarray,
    camera_matrix_right: np.ndarray,
    dist_coeffs_right: np.ndarray,
    rotation: np.ndarray,
    translation: np.ndarray,
    essential: np.ndarray,
    fundamental: np.ndarray,
    reprojection_error_left: float = 0.0,
    reprojection_error_right: float = 0.0,
    stereo_error: float = 0.0,
) -> StereoCalibration:
    rectify_left, rectify_right, projection_left, projection_right, disparity_to_depth, roi_left, roi_right = cv2.stereoRectify(
        cameraMatrix1=camera_matrix_left,
        distCoeffs1=dist_coeffs_left,
        cameraMatrix2=camera_matrix_right,
        distCoeffs2=dist_coeffs_right,
        imageSize=image_size,
        R=rotation,
        T=translation,
        flags=cv2.CALIB_ZERO_DISPARITY,
        alpha=0,
    )
    return StereoCalibration(
        image_size=image_size,
        camera_matrix_left=camera_matrix_left,
        dist_coeffs_left=dist_coeffs_left,
        camera_matrix_right=camera_matrix_right,
        dist_coeffs_right=dist_coeffs_right,
        rotation=rotation,
        translation=translation,
        essential=essential,
        fundamental=fundamental,
        rectify_left=rectify_left,
        rectify_right=rectify_right,
        projection_left=projection_left,
        projection_right=projection_right,
        disparity_to_depth=disparity_to_depth,
        roi_left=tuple(int(value) for value in roi_left),
        roi_right=tuple(int(value) for value in roi_right),
        reprojection_error_left=reprojection_error_left,
        reprojection_error_right=reprojection_error_right,
        stereo_error=stereo_error,
    )
