from __future__ import annotations

import math

from tennisbotcv_minimal.types import Detection, FrameSample, Prediction, Track


def summarize_run(
    samples: list[FrameSample],
    metrics_rows: list[dict],
    detections: list[list[Detection]],
    tracks: list[Track | None],
    predictions: list[Prediction | None],
) -> dict:
    total_frames = len(samples)
    gt_frames = 0
    detected_frames = 0
    detection_errors: list[float] = []
    track_lengths: list[int] = []
    current_track_length = 0
    prediction_errors: list[float] = []
    tracked_gt_frames = 0
    prev_track_id: int | None = None
    id_switches = 0

    for sample, frame_detections, track, prediction in zip(samples, detections, tracks, predictions):
        has_gt = sample.ball_x is not None and sample.ball_y is not None
        if has_gt:
            gt_frames += 1

        if frame_detections:
            detected_frames += 1
            if has_gt:
                best_detection = min(
                    frame_detections,
                    key=lambda item: math.dist((item.x, item.y), (sample.ball_x, sample.ball_y)),
                )
                detection_errors.append(math.dist((best_detection.x, best_detection.y), (sample.ball_x, sample.ball_y)))

        if track is not None and track.lost_count == 0:
            current_track_length += 1
            if has_gt:
                tracked_gt_frames += 1
                if prev_track_id is not None and track.track_id != prev_track_id:
                    id_switches += 1
                prev_track_id = track.track_id
        elif current_track_length > 0:
            track_lengths.append(current_track_length)
            current_track_length = 0
            if has_gt:
                prev_track_id = None
        elif has_gt:
            prev_track_id = None

        if prediction is not None:
            target_sample = _find_sample_by_frame_id(samples, prediction.future_frame_id)
            if target_sample and target_sample.ball_x is not None and target_sample.ball_y is not None:
                prediction_errors.append(math.dist((prediction.x, prediction.y), (target_sample.ball_x, target_sample.ball_y)))

    if current_track_length > 0:
        track_lengths.append(current_track_length)

    avg_latency_ms = 0.0
    if metrics_rows:
        avg_latency_ms = sum(float(row["latency_ms"]) for row in metrics_rows) / len(metrics_rows)

    return {
        "record_type": "summary",
        "total_frames": total_frames,
        "gt_frames": gt_frames,
        "detection_rate": round(_safe_div(detected_frames, gt_frames or total_frames), 4),
        "mean_detection_error_px": round(_mean_or_zero(detection_errors), 4),
        "mean_track_length": round(_mean_or_zero(track_lengths), 4),
        "track_continuity": round(_safe_div(tracked_gt_frames, gt_frames or total_frames), 4),
        "id_switches": id_switches,
        "avg_latency_ms": round(avg_latency_ms, 4),
        "mean_prediction_error_px": round(_mean_or_zero(prediction_errors), 4),
        "detection_source": "",
        "detection_confidence": "",
        "bbox_x": "",
        "bbox_y": "",
        "bbox_w": "",
        "bbox_h": "",
    }


def _find_sample_by_frame_id(samples: list[FrameSample], frame_id: int) -> FrameSample | None:
    for sample in samples:
        if sample.frame_id == frame_id:
            return sample
    return None


def _mean_or_zero(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def _safe_div(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator
