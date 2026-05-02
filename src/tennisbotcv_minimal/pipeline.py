from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import time

from tennisbotcv_minimal.court_calib import CalibratorSpec, CourtCalibrator
from tennisbotcv_minimal.datasets import DatasetSpec, build_dataset
from tennisbotcv_minimal.detectors import DetectorSpec, build_detector
from tennisbotcv_minimal.eval_utils import summarize_run
from tennisbotcv_minimal.logging_utils import append_jsonl, configure_logger, make_run_id, write_metrics_csv, write_run_meta
from tennisbotcv_minimal.predictor import LinearPredictor, ProjectilePredictor
from tennisbotcv_minimal.render import FrameRenderer, VideoRenderer
from tennisbotcv_minimal.state_estimator import KalmanStateEstimator, StateEstimator
from tennisbotcv_minimal.tracker import SimpleBallTracker
from tennisbotcv_minimal.types import BallState, Prediction


def _world_pred_to_pixel(calibrator: CourtCalibrator, pred: Prediction) -> Prediction:
    pix_traj = None
    if pred.trajectory_points:
        pix_traj = [calibrator.world_to_pixel(x, y) for x, y in pred.trajectory_points]

    pix_x, pix_y = calibrator.world_to_pixel(pred.x, pred.y)

    pix_landing: tuple[float, float] | None = None
    if pred.landing_x is not None and pred.landing_y is not None:
        pix_landing = calibrator.world_to_pixel(pred.landing_x, pred.landing_y)

    return Prediction(
        frame_id=pred.frame_id,
        timestamp=pred.timestamp,
        future_frame_id=pred.future_frame_id,
        x=pix_x,
        y=pix_y,
        confidence=pred.confidence,
        model_type=pred.model_type,
        landing_x=pix_landing[0] if pix_landing else None,
        landing_y=pix_landing[1] if pix_landing else None,
        time_to_landing=pred.time_to_landing,
        trajectory_points=pix_traj,
    )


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
        frame_start = time.perf_counter()
        frame_detections = detector.detect_all(sample)
        primary_detection = frame_detections[0] if frame_detections else None
        track = tracker.update(frame_detections)
        state = estimator.update(track)

        wx: float | None = None
        wy: float | None = None
        if calibrator is not None and state is not None:
            wx, wy, vx_w, vy_w = calibrator.pixel_to_world_full(state.x, state.y, state.vx, state.vy)
            world_state = BallState(
                frame_id=state.frame_id,
                timestamp=state.timestamp,
                x=wx,
                y=wy,
                vx=vx_w,
                vy=vy_w,
                confidence=state.confidence,
                source=state.source,
                last_observation_age_ms=state.last_observation_age_ms,
                tracking_status=state.tracking_status,
                is_predicted_only=state.is_predicted_only,
                position_covariance=state.position_covariance,
                velocity_covariance=state.velocity_covariance,
            )
            prediction = predictor.predict(world_state)
            render_prediction = _world_pred_to_pixel(calibrator, prediction) if prediction else None
        else:
            prediction = predictor.predict(state)
            render_prediction = prediction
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
                "pred_landing_x": "" if (prediction is None or prediction.landing_x is None) else round(prediction.landing_x, 3),
                "pred_landing_y": "" if (prediction is None or prediction.landing_y is None) else round(prediction.landing_y, 3),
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
                render_prediction,
            )

        if video_renderer is not None and sample.pixels is not None:
            video_renderer.render(
                sample.pixels,
                sample,
                primary_detection,
                track,
                state,
                render_prediction,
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

    rgb_threshold = detector_config["ball_rgb_threshold"]
    return DetectorSpec(
        kind=detector_type or "color_threshold",
        confidence_threshold=confidence_threshold,
        red_min=int(rgb_threshold["red_min"]),
        green_min=int(rgb_threshold["green_min"]),
        blue_max=int(rgb_threshold["blue_max"]),
    )


def _build_calibrator(config: dict) -> CourtCalibrator | None:
    court_config = config.get("court")
    if not court_config or not court_config.get("enabled"):
        return None

    pixel_raw = court_config.get("pixel_points", [])
    world_raw = court_config.get("world_points", [])
    if len(pixel_raw) < 4 or len(world_raw) < 4:
        return None

    pixel_points = [_parse_bracket_pair(p) for p in pixel_raw]
    world_points = [_parse_bracket_pair(p) for p in world_raw]
    return CourtCalibrator(CalibratorSpec(pixel_points=pixel_points, world_points=world_points))


def _parse_bracket_pair(raw) -> tuple[float, float]:
    s = str(raw).strip("[]() ")
    parts = s.split(",")
    return float(parts[0].strip()), float(parts[1].strip())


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
