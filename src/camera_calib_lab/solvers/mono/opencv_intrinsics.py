from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from camera_calib_lab.contracts.calibration import MonoCalibrationResult, ValidationResult
from camera_calib_lab.contracts.observations import ObservationSet
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.registries.solvers import register_solver


@dataclass(frozen=True)
class OpenCVMonoIntrinsicsSolver:
    id: str = "mono.opencv_intrinsics"
    name: str = "OpenCV mono intrinsics solver"
    topology: str = "mono"

    def solve(self, observations: ObservationSet) -> MonoCalibrationResult:
        if observations.topology != "mono":
            raise ValueError(f"{self.id} requires mono observations")
        views = observations.accepted_views()
        if len(views) < 3:
            return MonoCalibrationResult(
                result_id=f"{observations.observation_id}:{self.id}",
                method_id=self.id,
                status=ArtifactStatus.BLOCKED,
                image_size=observations.image_size,
                camera_matrix=None,
                dist_coeffs=None,
                metrics={"calibration_rms_px": None, "accepted_views": len(views)},
                diagnostics={"reason": "at least three accepted views are required"},
            )

        object_points = [np.asarray(view.object_points, dtype=np.float32) for view in views]
        image_points = [np.asarray(view.image_points, dtype=np.float32) for view in views]
        image_size = tuple(int(value) for value in observations.image_size)
        rms_px, camera_matrix, dist_coeffs, rvecs, tvecs = cv2.calibrateCamera(
            objectPoints=object_points,
            imagePoints=image_points,
            imageSize=image_size,
            cameraMatrix=None,
            distCoeffs=None,
        )
        per_view_rms = reprojection_rms_by_view(object_points, image_points, camera_matrix, dist_coeffs, rvecs, tvecs)
        validation = ValidationResult(
            validation_id=f"{observations.observation_id}:train_reprojection",
            metrics={
                "validation_rms_px": float(rms_px),
                "view_count": len(views),
            },
        )
        return MonoCalibrationResult(
            result_id=f"{observations.observation_id}:{self.id}",
            method_id=self.id,
            status=ArtifactStatus.READY,
            image_size=image_size,
            camera_matrix=tuple(tuple(float(item) for item in row) for row in camera_matrix.tolist()),
            dist_coeffs=tuple(float(item) for item in dist_coeffs.reshape(-1).tolist()),
            metrics={
                "calibration_rms_px": float(rms_px),
                "validation_rms_px": float(rms_px),
                "accepted_views": len(views),
                "point_count": int(sum(len(view.image_points) for view in views)),
                "per_view_rms_max_px": max(per_view_rms) if per_view_rms else None,
            },
            diagnostics={
                "per_view_rms_px": per_view_rms,
            },
            validation=validation,
        )


def reprojection_rms_by_view(
    object_points: list[np.ndarray],
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: tuple[np.ndarray, ...],
    tvecs: tuple[np.ndarray, ...],
) -> list[float]:
    values: list[float] = []
    for obj, img, rvec, tvec in zip(object_points, image_points, rvecs, tvecs):
        projected, _ = cv2.projectPoints(obj, rvec, tvec, camera_matrix, dist_coeffs)
        residual = projected.reshape(-1, 2) - img.reshape(-1, 2)
        rms = float(np.sqrt(np.mean(np.sum(residual * residual, axis=1))))
        values.append(rms)
    return values


register_solver(OpenCVMonoIntrinsicsSolver())
