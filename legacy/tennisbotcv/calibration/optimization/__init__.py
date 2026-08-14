"""Calibration optimization routines."""

from tennisbotcv.calibration.optimization.camera_calibration import (
    CALIBRATION_CRITERIA,
    INTRINSIC_PARAMETER_NAMES,
    calibration_stability_diagnostics,
    intrinsic_correlation_summary,
    map_intrinsic_values,
)
from tennisbotcv.calibration.optimization.photometric_objective import (
    affine_match,
    estimate_fringe_photometric_center,
    estimate_multifrequency_fringe_photometric_center,
    estimate_phase_photometric_center,
    linearize_observed_frame,
    photometric_center_seed,
    predict_fringe_observation,
    predict_phase_observation,
)

__all__ = [
    "CALIBRATION_CRITERIA",
    "INTRINSIC_PARAMETER_NAMES",
    "affine_match",
    "calibration_stability_diagnostics",
    "estimate_fringe_photometric_center",
    "estimate_multifrequency_fringe_photometric_center",
    "estimate_phase_photometric_center",
    "intrinsic_correlation_summary",
    "linearize_observed_frame",
    "map_intrinsic_values",
    "photometric_center_seed",
    "predict_fringe_observation",
    "predict_phase_observation",
]
