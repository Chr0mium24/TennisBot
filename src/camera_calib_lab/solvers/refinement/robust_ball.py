from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class RobustBallReport:
    threshold_px: float
    inlier_count: int
    outlier_count: int
    max_inlier_residual_px: float | None

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "threshold_px": float(self.threshold_px),
            "inlier_count": int(self.inlier_count),
            "outlier_count": int(self.outlier_count),
            "max_inlier_residual_px": self.max_inlier_residual_px,
        }


def robust_inlier_mask(
    residuals_px: np.ndarray,
    threshold_px: float | None = None,
    sigma_multiplier: float = 3.0,
) -> tuple[np.ndarray, RobustBallReport]:
    residuals = np.asarray(residuals_px, dtype=np.float64).reshape(-1, 2)
    norms = np.linalg.norm(residuals, axis=1)
    if threshold_px is None:
        threshold = adaptive_threshold(norms, sigma_multiplier=sigma_multiplier)
    else:
        threshold = float(threshold_px)
    mask = norms <= threshold
    inlier_norms = norms[mask]
    report = RobustBallReport(
        threshold_px=threshold,
        inlier_count=int(mask.sum()),
        outlier_count=int((~mask).sum()),
        max_inlier_residual_px=float(inlier_norms.max()) if len(inlier_norms) else None,
    )
    return mask, report


def adaptive_threshold(norms: np.ndarray, sigma_multiplier: float = 3.0) -> float:
    if len(norms) == 0:
        return 0.0
    median = float(np.median(norms))
    mad = float(np.median(np.abs(norms - median)))
    robust_sigma = 1.4826 * mad
    if robust_sigma <= 1e-12:
        return max(median, 1e-9)
    return median + float(sigma_multiplier) * robust_sigma
