from __future__ import annotations

from camera_calib_lab.methods.base import CalibrationMethod
from camera_calib_lab.registries.methods import register_method

register_method(
    CalibrationMethod(
        id="charuco.stereo.opencv",
        name="ChArUco stereo OpenCV calibration",
        topology="stereo",
        target_id="charuco.board",
        detector_id="charuco.opencv",
        solver_id="stereo.opencv_extrinsics",
        metric_ids=("detection_success_rate", "stereo_rms_px", "epipolar_rms_px", "rectification_y_p95_px"),
    )
)
