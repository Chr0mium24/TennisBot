from __future__ import annotations

from camera_calib_lab.methods.base import CalibrationMethod
from camera_calib_lab.registries.methods import register_method

register_method(
    CalibrationMethod(
        id="phase.mono.reprojection.strict",
        name="Phase mono reprojection calibration with strict gates",
        topology="mono",
        target_id="phase.screen",
        detector_id="phase.multifrequency_decode",
        solver_id="mono.opencv_intrinsics",
        metric_ids=(
            "detection_success_rate",
            "decode_center_rms_px",
            "decode_p95_px",
            "calibration_rms_px",
            "validation_rms_px",
            "pose_coverage_score",
        ),
        gate_id="phase.strict_capture_gate",
    )
)
