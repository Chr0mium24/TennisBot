from __future__ import annotations

import cv2
import numpy as np

from camera_calib_lab.contracts.calibration import MonoCalibrationResult, ValidationResult
from camera_calib_lab.contracts.observations import ObservationSet
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.solvers.mono.opencv_intrinsics import reprojection_rms_by_view


def refine_mono_intrinsics(
    observations: ObservationSet,
    camera_matrix: tuple[tuple[float, ...], ...] | np.ndarray,
    dist_coeffs: tuple[float, ...] | np.ndarray | None = None,
    method_id: str = "refinement.mono_bundle_adjustment",
) -> MonoCalibrationResult:
    if observations.topology != "mono":
        raise ValueError("mono refinement requires mono observations")
    views = observations.accepted_views()
    if len(views) < 3:
        return MonoCalibrationResult(
            result_id=f"{observations.observation_id}:{method_id}",
            method_id=method_id,
            status=ArtifactStatus.BLOCKED,
            image_size=observations.image_size,
            camera_matrix=None,
            dist_coeffs=None,
            metrics={"calibration_rms_px": None, "accepted_views": len(views)},
            diagnostics={"reason": "at least three accepted views are required for refinement"},
        )
    object_points = [np.asarray(view.object_points, dtype=np.float32) for view in views]
    image_points = [np.asarray(view.image_points, dtype=np.float32) for view in views]
    initial_matrix = np.asarray(camera_matrix, dtype=np.float64).reshape(3, 3)
    initial_dist = np.zeros((5, 1), dtype=np.float64) if dist_coeffs is None else np.asarray(dist_coeffs, dtype=np.float64).reshape(-1, 1)
    image_size = tuple(int(value) for value in observations.image_size)
    rms_px, refined_matrix, refined_dist, rvecs, tvecs = cv2.calibrateCamera(
        objectPoints=object_points,
        imagePoints=image_points,
        imageSize=image_size,
        cameraMatrix=initial_matrix.copy(),
        distCoeffs=initial_dist.copy(),
        flags=cv2.CALIB_USE_INTRINSIC_GUESS,
    )
    per_view_rms = reprojection_rms_by_view(object_points, image_points, refined_matrix, refined_dist, rvecs, tvecs)
    validation = ValidationResult(
        validation_id=f"{observations.observation_id}:refined_reprojection",
        metrics={"validation_rms_px": float(rms_px), "view_count": len(views)},
    )
    return MonoCalibrationResult(
        result_id=f"{observations.observation_id}:{method_id}",
        method_id=method_id,
        status=ArtifactStatus.READY,
        image_size=image_size,
        camera_matrix=tuple(tuple(float(item) for item in row) for row in refined_matrix.tolist()),
        dist_coeffs=tuple(float(item) for item in refined_dist.reshape(-1).tolist()),
        metrics={
            "calibration_rms_px": float(rms_px),
            "validation_rms_px": float(rms_px),
            "accepted_views": len(views),
            "point_count": int(sum(len(view.image_points) for view in views)),
            "per_view_rms_max_px": max(per_view_rms) if per_view_rms else None,
        },
        diagnostics={
            "initial_camera_matrix": initial_matrix.tolist(),
            "initial_dist_coeffs": initial_dist.reshape(-1).tolist(),
            "per_view_rms_px": per_view_rms,
        },
        validation=validation,
    )
