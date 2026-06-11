from __future__ import annotations

from camera_calib_lab.methods.base import CalibrationMethod
from camera_calib_lab.registries.methods import register_method

register_method(
    CalibrationMethod(
        id="checkerboard.mono.opencv",
        name="Checkerboard mono OpenCV calibration",
        topology="mono",
        target_id="checkerboard.board",
        detector_id="checkerboard.opencv",
        solver_id="mono.opencv_intrinsics",
        metric_ids=("detection_success_rate", "calibration_rms_px", "validation_rms_px", "pose_coverage_score"),
    )
)
