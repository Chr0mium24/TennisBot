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

register_method(
    CalibrationMethod(
        id="phase.mono.reprojection.relaxed",
        name="Phase mono reprojection calibration with relaxed gates",
        topology="mono",
        target_id="phase.screen",
        detector_id="phase.multifrequency_decode.relaxed",
        solver_id="mono.opencv_intrinsics",
        metric_ids=(
            "detection_success_rate",
            "decode_center_rms_px",
            "decode_p95_px",
            "calibration_rms_px",
            "validation_rms_px",
            "pose_coverage_score",
        ),
        gate_id="phase.relaxed_capture_gate",
    )
)

register_method(
    CalibrationMethod(
        id="phase.mono.photometric_candidate_reprojection",
        name="Phase mono reprojection with source-space ROI photometric refinement",
        topology="mono",
        target_id="phase.screen",
        detector_id="phase.multifrequency_decode.photometric_refined",
        solver_id="mono.opencv_intrinsics",
        metric_ids=(
            "detection_success_rate",
            "roi_center_rms_px",
            "roi_center_p95_px",
            "photometric_residual_rms",
            "calibration_rms_px",
            "validation_rms_px",
        ),
        gate_id="phase.photometric_candidate_gate",
    )
)
