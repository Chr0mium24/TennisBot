from __future__ import annotations

from typing import Any

import cv2
import numpy as np


CALIBRATION_CRITERIA = (
    cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
    200,
    1e-12,
)

INTRINSIC_PARAMETER_NAMES = ["fx", "fy", "cx", "cy", "k1", "k2", "p1", "p2", "k3"]


def calibration_stability_diagnostics(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: tuple[np.ndarray, ...],
    tvecs: tuple[np.ndarray, ...],
) -> dict[str, Any]:
    dist_count = int(np.asarray(dist_coeffs).size)
    intrinsic_count = 4 + dist_count
    view_count = len(image_points)
    parameter_count = intrinsic_count + 6 * view_count
    jacobian_blocks = []
    residual_blocks = []
    for view_index, (observed, rvec, tvec) in enumerate(zip(image_points, rvecs, tvecs)):
        projected, local_jacobian = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        residual_blocks.append((projected.reshape(-1, 2) - observed).reshape(-1))
        local = np.asarray(local_jacobian, dtype=np.float64)
        view_jacobian = np.zeros((local.shape[0], parameter_count), dtype=np.float64)
        view_jacobian[:, :intrinsic_count] = np.concatenate(
            [local[:, 6:10], local[:, 10 : 10 + dist_count]],
            axis=1,
        )
        extrinsic_offset = intrinsic_count + 6 * view_index
        view_jacobian[:, extrinsic_offset : extrinsic_offset + 3] = local[:, 0:3]
        view_jacobian[:, extrinsic_offset + 3 : extrinsic_offset + 6] = local[:, 3:6]
        jacobian_blocks.append(view_jacobian)
    if not jacobian_blocks:
        return {
            "residual_degrees_of_freedom": 0,
            "parameter_count": parameter_count,
            "jacobian_rank": 0,
            "jacobian_nullity": parameter_count,
            "normalized_condition_number": None,
            "max_intrinsic_abs_correlation": None,
            "max_intrinsic_correlation_pair": None,
            "jacobian_std_intrinsics": {},
        }
    jacobian = np.vstack(jacobian_blocks)
    residuals = np.concatenate(residual_blocks)
    column_norms = np.linalg.norm(jacobian, axis=0)
    active_columns = column_norms > 1e-12
    normalized_condition_number = None
    rank = 0
    if np.any(active_columns):
        normalized = jacobian[:, active_columns] / column_norms[active_columns][None, :]
        singular_values = np.linalg.svd(normalized, compute_uv=False)
        if singular_values.size:
            tolerance = np.finfo(np.float64).eps * max(normalized.shape) * float(singular_values[0])
            positive = singular_values[singular_values > tolerance]
            rank = int(len(positive))
            if len(positive):
                normalized_condition_number = float(positive[0] / positive[-1])
    dof = int(max(0, residuals.size - parameter_count))
    sigma2 = float(np.dot(residuals, residuals) / max(dof, 1))
    covariance = sigma2 * np.linalg.pinv(jacobian.T @ jacobian, rcond=1e-12)
    std_values = np.sqrt(np.maximum(np.diag(covariance), 0.0))
    intrinsic_std = {
        name: float(std_values[index])
        for index, name in enumerate(INTRINSIC_PARAMETER_NAMES[:intrinsic_count])
    }
    max_correlation, max_pair = intrinsic_correlation_summary(covariance[:intrinsic_count, :intrinsic_count])
    return {
        "residual_degrees_of_freedom": dof,
        "parameter_count": int(parameter_count),
        "jacobian_rank": rank,
        "jacobian_nullity": int(parameter_count - rank),
        "normalized_condition_number": normalized_condition_number,
        "max_intrinsic_abs_correlation": max_correlation,
        "max_intrinsic_correlation_pair": max_pair,
        "jacobian_std_intrinsics": intrinsic_std,
    }


def intrinsic_correlation_summary(covariance: np.ndarray) -> tuple[float | None, list[str] | None]:
    if covariance.size == 0:
        return None, None
    std = np.sqrt(np.maximum(np.diag(covariance), 0.0))
    denominator = np.outer(std, std)
    with np.errstate(divide="ignore", invalid="ignore"):
        correlation = np.divide(covariance, denominator, out=np.zeros_like(covariance), where=denominator > 0)
    np.fill_diagonal(correlation, 0.0)
    if not np.any(np.isfinite(correlation)):
        return None, None
    abs_corr = np.abs(correlation)
    flat_index = int(np.nanargmax(abs_corr))
    row, col = np.unravel_index(flat_index, abs_corr.shape)
    value = float(abs_corr[row, col])
    names = INTRINSIC_PARAMETER_NAMES[: covariance.shape[0]]
    return value, [names[row], names[col]]


def map_intrinsic_values(values: np.ndarray) -> dict[str, float]:
    flat = np.asarray(values, dtype=np.float64).reshape(-1)
    count = min(len(flat), len(INTRINSIC_PARAMETER_NAMES))
    return {name: float(flat[index]) for index, name in enumerate(INTRINSIC_PARAMETER_NAMES[:count])}
