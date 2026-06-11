from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from camera_calib_lab.contracts.experiment import ExperimentResult


@dataclass(frozen=True)
class MethodPrediction:
    method: str
    readiness_score: float
    failure_probability: float
    expected_rms_px: float | None
    recommendations: tuple[str, ...]

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "readiness_score": float(self.readiness_score),
            "failure_probability": float(self.failure_probability),
            "expected_rms_px": self.expected_rms_px,
            "recommendations": list(self.recommendations),
        }


def prediction_report_from_result(result: ExperimentResult) -> dict[str, Any]:
    method_rows = result.metrics.get("method_rows", [])
    predictions = [predict_method_readiness(row) for row in method_rows if isinstance(row, dict)]
    ready_predictions = sorted(predictions, key=lambda item: item.readiness_score, reverse=True)
    best = ready_predictions[0] if ready_predictions else None
    return {
        "schema_version": 1,
        "experiment_id": result.experiment_id,
        "run_id": result.run_id,
        "source": "experiment_metrics",
        "method_predictions": [item.to_json_dict() for item in predictions],
        "best_method": best.method if best else None,
        "overall_readiness_score": best.readiness_score if best else 0.0,
        "overall_failure_probability": best.failure_probability if best else 1.0,
        "recommendations": combined_recommendations(predictions),
    }


def predict_method_readiness(row: dict[str, Any]) -> MethodPrediction:
    method = str(row.get("method", "unknown"))
    status = str(row.get("status", "unknown"))
    metrics = row.get("metrics", {})
    if not isinstance(metrics, dict):
        metrics = {}
    accepted_views = int(float(metrics.get("accepted_views", 0) or 0))
    point_count = int(float(metrics.get("point_count", 0) or 0))
    detection_rate = float(metrics.get("detection_success_rate", 1.0 if accepted_views > 0 else 0.0) or 0.0)
    validation_rms = optional_float(metrics.get("validation_rms_px"))
    calibration_rms = optional_float(metrics.get("calibration_rms_px"))
    decode_rms = optional_float(metrics.get("decode_center_rms_px"))
    primary_error = first_present(validation_rms, calibration_rms, decode_rms)
    score = readiness_score(
        status=status,
        accepted_views=accepted_views,
        point_count=point_count,
        detection_rate=detection_rate,
        error_px=primary_error,
    )
    return MethodPrediction(
        method=method,
        readiness_score=score,
        failure_probability=1.0 - score,
        expected_rms_px=expected_rms(primary_error, detection_rate, accepted_views),
        recommendations=tuple(method_recommendations(status, accepted_views, point_count, detection_rate, primary_error)),
    )


def readiness_score(
    status: str,
    accepted_views: int,
    point_count: int,
    detection_rate: float,
    error_px: float | None,
) -> float:
    if status not in {"ready", "partial"}:
        return 0.0
    view_score = clamp(accepted_views / 8.0)
    point_score = clamp(point_count / 200.0) if point_count else view_score
    detection_score = clamp(detection_rate)
    if error_px is None:
        error_score = 0.55
    else:
        error_score = clamp(1.0 / (1.0 + max(0.0, error_px)))
    return clamp(0.30 * view_score + 0.25 * point_score + 0.25 * detection_score + 0.20 * error_score)


def expected_rms(error_px: float | None, detection_rate: float, accepted_views: int) -> float | None:
    if error_px is None:
        return None
    view_factor = 1.0 + max(0, 8 - accepted_views) * 0.04
    detection_factor = 1.0 + max(0.0, 1.0 - detection_rate) * 0.5
    return float(error_px * view_factor * detection_factor)


def method_recommendations(
    status: str,
    accepted_views: int,
    point_count: int,
    detection_rate: float,
    error_px: float | None,
) -> list[str]:
    recommendations = []
    if status not in {"ready", "partial"}:
        recommendations.append("Fix failed method execution before using this result for prediction.")
    if accepted_views < 8:
        recommendations.append("Capture more accepted views; target at least 8 for a stable MVP calibration.")
    if point_count and point_count < 200:
        recommendations.append("Increase visible target coverage or use a target with more detected points.")
    if detection_rate < 0.85:
        recommendations.append("Improve lighting, exposure, focus, or target visibility before calibration.")
    if error_px is not None and error_px > 1.0:
        recommendations.append("Add more tilted and edge-of-frame views; current residuals are above 1 px.")
    if not recommendations:
        recommendations.append("Current metrics are ready for package export or real-data comparison.")
    return recommendations


def combined_recommendations(predictions: list[MethodPrediction]) -> list[str]:
    if not predictions:
        return ["Run at least one method before generating a prediction report."]
    seen = set()
    combined = []
    for prediction in sorted(predictions, key=lambda item: item.readiness_score, reverse=True):
        for item in prediction.recommendations:
            if item not in seen:
                seen.add(item)
                combined.append(item)
    return combined


def first_present(*values: float | None) -> float | None:
    for value in values:
        if value is not None:
            return value
    return None


def optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return min(high, max(low, float(value)))
