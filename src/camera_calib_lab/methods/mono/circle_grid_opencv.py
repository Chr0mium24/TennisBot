from __future__ import annotations

from camera_calib_lab.methods.base import CalibrationMethod
from camera_calib_lab.registries.methods import register_method

register_method(
    CalibrationMethod(
        id="circle_grid.mono.opencv",
        name="Circle-grid mono OpenCV calibration",
        topology="mono",
        target_id="circle_grid.board",
        detector_id="circle_grid.opencv",
        solver_id="mono.opencv_intrinsics",
        metric_ids=("detection_success_rate", "calibration_rms_px", "validation_rms_px", "pose_coverage_score"),
    )
)
