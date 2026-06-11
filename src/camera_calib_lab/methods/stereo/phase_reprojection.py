from __future__ import annotations

from camera_calib_lab.methods.base import CalibrationMethod
from camera_calib_lab.registries.methods import register_method

register_method(
    CalibrationMethod(
        id="phase.stereo.reprojection.strict",
        name="Phase stereo reprojection calibration with strict gates",
        topology="stereo",
        target_id="phase.screen",
        detector_id="phase.multifrequency_decode",
        solver_id="stereo.opencv_extrinsics",
        metric_ids=(
            "detection_success_rate",
            "decode_center_rms_px",
            "decode_p95_px",
            "stereo_rms_px",
            "epipolar_rms_px",
            "rectification_y_p95_px",
        ),
        gate_id="phase.strict_capture_gate",
    )
)

register_method(
    CalibrationMethod(
        id="phase.stereo.reprojection.relaxed",
        name="Phase stereo reprojection calibration with relaxed gates",
        topology="stereo",
        target_id="phase.screen",
        detector_id="phase.multifrequency_decode.relaxed",
        solver_id="stereo.opencv_extrinsics",
        metric_ids=(
            "detection_success_rate",
            "decode_center_rms_px",
            "decode_p95_px",
            "stereo_rms_px",
            "epipolar_rms_px",
            "rectification_y_p95_px",
        ),
        gate_id="phase.relaxed_capture_gate",
    )
)
