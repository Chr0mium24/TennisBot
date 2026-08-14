from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from camera_calib_lab.registries.metrics import register_metric


@dataclass(frozen=True)
class PayloadMetric:
    id: str
    name: str
    key: str

    def compute(self, payload: dict[str, Any]) -> float | int | None:
        value = payload.get(self.key)
        if value is None:
            return None
        if isinstance(value, (float, int)):
            return value
        return None


for metric_id in (
    "detection_success_rate",
    "calibration_rms_px",
    "validation_rms_px",
    "held_out_validation_rms_px",
    "pose_coverage_score",
    "decode_center_rms_px",
    "decode_p95_px",
    "roi_center_rms_px",
    "roi_center_p95_px",
    "photometric_residual_rms",
    "fullboard_center_rms_px",
    "fullboard_corner_rms_px",
    "fullboard_residual_rms",
    "grid_validation_image_rms_px",
    "route_readiness_score",
    "p1_readiness_score",
    "best_phase_validation_rms_px",
    "multiview_validation_rms_px",
    "sweep_validation_rms_px",
    "fullboard_grid_validation_image_rms_px",
    "stereo_rms_px",
    "epipolar_rms_px",
    "rectification_y_p95_px",
):
    register_metric(PayloadMetric(id=metric_id, name=metric_id.replace("_", " "), key=metric_id))
