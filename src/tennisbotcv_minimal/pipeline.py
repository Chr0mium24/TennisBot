from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import time

from tennisbotcv_minimal.court_calib import CalibratorSpec, CourtCalibrator
from tennisbotcv_minimal.court_detector import detect_court_corners
from tennisbotcv_minimal.vp_calib import find_homography_from_lines
from tennisbotcv_minimal.datasets import DatasetSpec, build_dataset
from tennisbotcv_minimal.detectors import DetectorSpec, build_detector
from tennisbotcv_minimal.eval_utils import summarize_run
from tennisbotcv_minimal.logging_utils import append_jsonl, configure_logger, make_run_id, write_metrics_csv, write_run_meta
from tennisbotcv_minimal.predictor import LinearPredictor, ProjectilePredictor
from tennisbotcv_minimal.render import FrameRenderer, VideoRenderer
from tennisbotcv_minimal.state_estimator import KalmanStateEstimator, StateEstimator
from tennisbotcv_minimal.tracker import SimpleBallTracker
from tennisbotcv_minimal.types import BallState, Prediction


def run_pipeline(config: dict, repo_root: Path) -> Path:
    experiment_name = str(config["experiment_name"])
    input_mode = str(config["input"]["mode"])
    run_id = make_run_id(experiment_name)
    output_root = repo_root / str(config["output"]["root_dir"]) / run_id
    frames_dir = output_root / "debug_frames"
    output_root.mkdir(parents=True, exist_ok=True)
    frames_dir.mkdir(parents=True, exist_ok=True)

    logger = configure_logger(output_root / "app.log")
    write_run_meta(
        output_root / "run_meta.yaml",
        {
            "run_id": run_id,
            "experiment_name": experiment_name,
            "input_source": config["input"]["path"],
            "input_mode": input_mode,
            "operator": "codex",
            "notes": "minimal offline loop scaffold",
        },
    )

    dataset = build_dataset(
        DatasetSpec(
            mode=input_mode,
            path=repo_root / str(config["input"]["path"]),
            fps=float(config["input"].get("fps", 0)) or None,
        )
    )
    samples = dataset.load()
    detector = build_detector(_build_detector_spec(config, input_mode))
    tracker = SimpleBallTracker(float(config["pipeline"]["tracker"]["max_match_distance_px"]))
    estimator = _build_estimator(config)
    predictor = _build_predictor(config)
    calibrator = _build_calibrator(config)
    auto_calibrate = bool(config.get("court", {}).get("auto_detect", False))
    auto_calibrated = False

    renderer = FrameRenderer(int(config["render"]["width"]), int(config["render"]["height"]))
    video_path: Path | None = None
    video_renderer: VideoRenderer | None = None
    save_video = bool(config["render"].get("save_debug_video", False))
    if input_mode == "video_file" and save_video:
        fps = float(config["input"].get("fps", 25.0) or 25.0)
        video_path = output_root / "debug_video.mp4"
        video_renderer = VideoRenderer(
            video_path,
            fps,
            int(config["render"]["width"]),
            int(config["render"]["height"]),
        )

    metrics_rows: list[dict] = []
    detections: list = []
    tracks: list = []
    predictions: list = []
    total_start = time.perf_counter()

    for sample in samples:
        if auto_calibrate and not auto_calibrated and sample.pixels is not None:
            corners = detect_court_corners(sample.pixels)
            if corners is None:
                corners = find_homography_from_lines(sample.pixels)
            if corners is not None:
                calibrator = _build_calibrator(config, auto_corners=corners)
            auto_calibrated = True

        frame_start = time.perf_counter()
        frame_detections = detector.detect_all(sample)
        primary_detection = frame_detections[0] if frame_detections else None
        track = tracker.update(frame_detections)
        state = estimator.update(track)

        wx: float | None = None
        wy: float | None = None
        if calibrator is not None and track is not None:
            wx, wy = calibrator.pixel_to_world(track.x, track.y)

        prediction = predictor.predict(state)

        world_landing_x: float | None = None
        world_landing_y: float | None = None
        pred_world_x: float | None = None
        pred_world_y: float | None = None
        world_traj: list[tuple[float, float]] | None = None
        if calibrator is not None and prediction is not None:
            pred_world_x, pred_world_y = calibrator.pixel_to_world(prediction.x, prediction.y)
            if prediction.trajectory_points is not None:
                world_traj = [calibrator.pixel_to_world(x, y) for x, y in prediction.trajectory_points]
            if prediction.landing_x is not None and prediction.landing_y is not None:
                world_landing_x, world_landing_y = calibrator.pixel_to_world(
                    prediction.landing_x, prediction.landing_y
                )
        detections.append(frame_detections)
        tracks.append(track)
        predictions.append(prediction)
        latency_ms = (time.perf_counter() - frame_start) * 1000.0

        event = {
            "ts": sample.timestamp,
            "level": "INFO",
            "module": "visual_perception_core",
            "event": "frame_processed",
            "run_id": run_id,
            "frame_id": sample.frame_id,
            "track_id": None if track is None else track.track_id,
            "camera_id": "offline_sample",
            "latency_ms": round(latency_ms, 3),
            "msg": "minimal frame processed",
            "detected": bool(frame_detections),
            "num_detections": len(frame_detections),
            "predicted": prediction is not None,
        }
        if primary_detection is not None:
            event.update(
                {
                    "detection_confidence": round(primary_detection.confidence, 4),
                    "detection_source": primary_detection.source,
                    "bbox_x": round(primary_detection.bbox_x, 3),
                    "bbox_y": round(primary_detection.bbox_y, 3),
                    "bbox_w": round(primary_detection.bbox_w, 3),
                    "bbox_h": round(primary_detection.bbox_h, 3),
                }
            )
        append_jsonl(output_root / "events.jsonl", event)

        metrics_rows.append(
            {
                "frame_id": sample.frame_id,
                "timestamp": sample.timestamp,
                "detected": int(bool(frame_detections)),
                "num_detections": len(frame_detections),
                "detection_source": "" if primary_detection is None else primary_detection.source,
                "detection_confidence": "" if primary_detection is None else round(primary_detection.confidence, 3),
                "bbox_x": "" if primary_detection is None else round(primary_detection.bbox_x, 3),
                "bbox_y": "" if primary_detection is None else round(primary_detection.bbox_y, 3),
                "bbox_w": "" if primary_detection is None else round(primary_detection.bbox_w, 3),
                "bbox_h": "" if primary_detection is None else round(primary_detection.bbox_h, 3),
                "track_id": "" if track is None else track.track_id,
                "track_confidence": "" if track is None else round(track.confidence, 3),
                "track_lost_count": "" if track is None else track.lost_count,
                "predict_available": int(prediction is not None),
                "latency_ms": round(latency_ms, 3),
                "landing_x": "" if prediction is None else round(prediction.x, 3),
                "landing_y": "" if prediction is None else round(prediction.y, 3),
                "time_to_landing": "" if prediction is None else round(prediction.future_frame_id - sample.frame_id, 3),
                "world_x": "" if wx is None else round(wx, 3),
                "world_y": "" if wy is None else round(wy, 3),
                "pred_world_x": "" if pred_world_x is None else round(pred_world_x, 3),
                "pred_world_y": "" if pred_world_y is None else round(pred_world_y, 3),
                "pred_landing_x": "" if world_landing_x is None else round(world_landing_x, 3),
                "pred_landing_y": "" if world_landing_y is None else round(world_landing_y, 3),
                "pred_time_to_landing": "" if (prediction is None or prediction.time_to_landing is None) else round(prediction.time_to_landing, 3),
            }
        )

        if config["render"]["save_debug_frames"]:
            renderer.render(
                frames_dir / f"frame_{sample.frame_id:04d}.ppm",
                sample,
                primary_detection,
                track,
                state,
                prediction,
            )

        if video_renderer is not None and sample.pixels is not None:
            video_renderer.render(
                sample.pixels,
                sample,
                primary_detection,
                track,
                state,
                prediction,
            )

        logger.info(
            "frame=%s detected=%s track=%s predicted=%s latency_ms=%.3f",
            sample.frame_id,
            bool(frame_detections),
            None if track is None else track.track_id,
            prediction is not None,
            latency_ms,
        )

        if state is not None:
            state_event = dict(asdict(state))
            if wx is not None:
                state_event["world_x"] = round(wx, 3)
                state_event["world_y"] = round(wy, 3)
            append_jsonl(
                output_root / "events.jsonl",
                {
                    "ts": sample.timestamp,
                    "level": "INFO",
                    "module": "state_estimator",
                    "event": "state_updated",
                    "run_id": run_id,
                    "frame_id": sample.frame_id,
                    "track_id": track.track_id if track is not None else None,
                    "camera_id": "offline_sample",
                    "latency_ms": round(latency_ms, 3),
                    "msg": "ball state updated",
                    **state_event,
                },
            )

    total_time = time.perf_counter() - total_start
    summary_row = summarize_run(samples, metrics_rows, detections, tracks, predictions)
    metrics_rows.append(summary_row)
    write_metrics_csv(output_root / "metrics.csv", metrics_rows)
    append_jsonl(
        output_root / "events.jsonl",
        {
            "ts": samples[-1].timestamp if samples else 0.0,
            "level": "INFO",
            "module": "eval",
            "event": "summary_ready",
            "run_id": run_id,
            "frame_id": None,
            "track_id": None,
            "camera_id": "offline_sample",
            "latency_ms": round(summary_row["avg_latency_ms"], 3),
            "msg": "run summary generated",
            **summary_row,
        },
    )
    if video_renderer is not None:
        video_renderer.release()
    logger.info("completed frames=%s total_time_s=%.3f", len(samples), total_time)
    return output_root


def _build_detector_spec(config: dict, input_mode: str) -> DetectorSpec:
    detector_config = config["pipeline"]["detector"]
    detector_type = str(detector_config.get("type", "")).strip()
    confidence_threshold = float(detector_config["confidence_threshold"])
    if detector_type == "ground_truth" or input_mode == "track_jsonl":
        return DetectorSpec(
            kind="ground_truth",
            confidence_threshold=confidence_threshold,
        )

    if detector_type == "external_detections":
        detections_path = detector_config.get("detections_path")
        if not detections_path:
            input_path = Path(str(config["input"]["path"]))
            detections_path = str(input_path / "detections.jsonl")
        return DetectorSpec(
            kind="external_detections",
            confidence_threshold=confidence_threshold,
            detections_path=Path(str(detections_path)),
        )

    if detector_type == "yolo":
        roi = detector_config.get("roi", {})
        return DetectorSpec(
            kind="yolo",
            confidence_threshold=confidence_threshold,
            yolo_model_path=str(detector_config.get("model_path", "yolov8n.pt")),
            yolo_class_names=_parse_str_tuple(
                detector_config.get("class_names", ["sports ball", "tennis ball", "ball"])
            ),
            yolo_class_ids=_parse_int_tuple(detector_config.get("class_ids", [])),
            yolo_imgsz=_optional_int(detector_config.get("imgsz")),
            yolo_device=_optional_str(detector_config.get("device")),
            roi_x_min=_optional_int(roi.get("x_min")),
            roi_y_min=_optional_int(roi.get("y_min")),
            roi_x_max=_optional_int(roi.get("x_max")),
            roi_y_max=_optional_int(roi.get("y_max")),
        )

    rgb_threshold = detector_config["ball_rgb_threshold"]
    hsv_threshold = detector_config.get("ball_hsv_threshold", {})
    roi = detector_config.get("roi", {})
    max_area_raw = detector_config.get("max_area_px")
    max_area_px = int(max_area_raw) if max_area_raw not in (None, "") else None
    return DetectorSpec(
        kind=detector_type or "color_threshold",
        confidence_threshold=confidence_threshold,
        red_min=int(rgb_threshold["red_min"]),
        green_min=int(rgb_threshold["green_min"]),
        blue_max=int(rgb_threshold["blue_max"]),
        hue_min=int(hsv_threshold.get("hue_min", 25)),
        hue_max=int(hsv_threshold.get("hue_max", 45)),
        saturation_min=int(hsv_threshold.get("saturation_min", 70)),
        value_min=int(hsv_threshold.get("value_min", 150)),
        min_area_px=int(detector_config.get("min_area_px", 1)),
        max_area_px=max_area_px,
        motion_threshold=int(detector_config.get("motion_threshold", 12)),
        motion_blur_kernel=int(detector_config.get("motion_blur_kernel", 5)),
        min_box_size_px=int(detector_config.get("min_box_size_px", 2)),
        max_box_size_px=int(detector_config.get("max_box_size_px", 40)),
        max_aspect_ratio=float(detector_config.get("max_aspect_ratio", 3.0)),
        roi_padding_px=int(detector_config.get("roi_padding_px", 20)),
        temporal_max_distance_px=float(detector_config.get("temporal_max_distance_px", 160.0)),
        temporal_score_weight=float(detector_config.get("temporal_score_weight", 0.35)),
        roi_x_min=_optional_int(roi.get("x_min")),
        roi_y_min=_optional_int(roi.get("y_min")),
        roi_x_max=_optional_int(roi.get("x_max")),
        roi_y_max=_optional_int(roi.get("y_max")),
    )


def _build_calibrator(config: dict, auto_corners: list[tuple[float, float]] | None = None) -> CourtCalibrator | None:
    court_config = config.get("court")
    if not court_config or not court_config.get("enabled"):
        return None

    world_raw = court_config.get("world_points", [])
    if len(world_raw) < 4:
        return None
    world_points = [_parse_bracket_pair(p) for p in world_raw]

    auto_detect = court_config.get("auto_detect", False)
    if auto_detect and auto_corners is not None and len(auto_corners) >= 4:
        return CourtCalibrator(CalibratorSpec(
            pixel_points=list(auto_corners),
            world_points=world_points,
        ))

    pixel_raw = court_config.get("pixel_points", [])
    if len(pixel_raw) < 4:
        return None

    pixel_points = [_parse_bracket_pair(p) for p in pixel_raw]
    return CourtCalibrator(CalibratorSpec(pixel_points=pixel_points, world_points=world_points))


def _parse_bracket_pair(raw) -> tuple[float, float]:
    s = str(raw).strip("[]() ")
    parts = s.split(",")
    return float(parts[0].strip()), float(parts[1].strip())


def _optional_int(raw) -> int | None:
    if raw in (None, ""):
        return None
    return int(raw)


def _optional_str(raw) -> str | None:
    if raw in (None, ""):
        return None
    return str(raw)


def _parse_str_tuple(raw) -> tuple[str, ...]:
    if raw in (None, ""):
        return ()
    if isinstance(raw, str):
        return (raw,)
    return tuple(str(item) for item in raw)


def _parse_int_tuple(raw) -> tuple[int, ...]:
    if raw in (None, ""):
        return ()
    if isinstance(raw, int):
        return (raw,)
    if isinstance(raw, str):
        return (int(raw),)
    return tuple(int(item) for item in raw)


def _build_estimator(config: dict):
    estimator_type = str(config["pipeline"].get("estimator", {}).get("type", "")).strip()
    if estimator_type == "kalman":
        process_noise = float(config["pipeline"]["estimator"].get("process_noise", 1.0))
        measurement_noise = float(config["pipeline"]["estimator"].get("measurement_noise", 0.5))
        return KalmanStateEstimator(process_noise=process_noise, measurement_noise=measurement_noise)
    return StateEstimator()


def _build_predictor(config: dict):
    predictor_type = str(config["pipeline"].get("predictor", {}).get("type", "")).strip()
    horizon = int(config["pipeline"]["predictor"]["horizon_frames"])
    if predictor_type == "projectile":
        gravity = float(config["pipeline"]["predictor"].get("gravity", 9.81))
        y_ground_raw = config["pipeline"]["predictor"].get("y_ground")
        y_ground = float(y_ground_raw) if y_ground_raw is not None and y_ground_raw != "" else None
        return ProjectilePredictor(horizon_frames=horizon, gravity=gravity, y_ground=y_ground)
    return LinearPredictor(horizon_frames=horizon)
