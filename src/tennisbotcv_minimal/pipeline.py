from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import time

from tennisbotcv_minimal.detector import DummyBallDetector
from tennisbotcv_minimal.io_utils import load_samples
from tennisbotcv_minimal.logging_utils import append_jsonl, configure_logger, make_run_id, write_metrics_csv, write_run_meta
from tennisbotcv_minimal.predictor import LinearPredictor
from tennisbotcv_minimal.render import FrameRenderer
from tennisbotcv_minimal.state_estimator import StateEstimator
from tennisbotcv_minimal.tracker import SimpleBallTracker


def run_pipeline(config: dict, repo_root: Path) -> Path:
    experiment_name = str(config["experiment_name"])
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
            "operator": "codex",
            "notes": "minimal offline loop scaffold",
        },
    )

    samples = load_samples(repo_root / str(config["input"]["path"]))
    detector = DummyBallDetector(float(config["pipeline"]["detector"]["confidence_threshold"]))
    tracker = SimpleBallTracker(float(config["pipeline"]["tracker"]["max_match_distance_px"]))
    estimator = StateEstimator()
    predictor = LinearPredictor(int(config["pipeline"]["predictor"]["horizon_frames"]))
    renderer = FrameRenderer(int(config["render"]["width"]), int(config["render"]["height"]))

    metrics_rows: list[dict] = []
    total_start = time.perf_counter()

    for sample in samples:
        frame_start = time.perf_counter()
        detection = detector.detect(sample)
        track = tracker.update(detection)
        state = estimator.update(track)
        prediction = predictor.predict(state)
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
            "detected": detection is not None,
            "predicted": prediction is not None,
        }
        append_jsonl(output_root / "events.jsonl", event)

        metrics_rows.append(
            {
                "frame_id": sample.frame_id,
                "timestamp": sample.timestamp,
                "detected": int(detection is not None),
                "num_detections": 0 if detection is None else 1,
                "track_id": "" if track is None else track.track_id,
                "track_confidence": "" if track is None else round(track.confidence, 3),
                "predict_available": int(prediction is not None),
                "latency_ms": round(latency_ms, 3),
                "landing_x": "" if prediction is None else round(prediction.x, 3),
                "landing_y": "" if prediction is None else round(prediction.y, 3),
                "time_to_landing": "" if prediction is None else round(prediction.future_frame_id - sample.frame_id, 3),
            }
        )

        if config["render"]["save_debug_frames"]:
            renderer.render(
                frames_dir / f"frame_{sample.frame_id:04d}.ppm",
                sample,
                detection,
                track,
                state,
                prediction,
            )

        logger.info(
            "frame=%s detected=%s track=%s predicted=%s latency_ms=%.3f",
            sample.frame_id,
            detection is not None,
            None if track is None else track.track_id,
            prediction is not None,
            latency_ms,
        )

        if state is not None:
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
                    **asdict(state),
                },
            )

    total_time = time.perf_counter() - total_start
    write_metrics_csv(output_root / "metrics.csv", metrics_rows)
    logger.info("completed frames=%s total_time_s=%.3f", len(samples), total_time)
    return output_root
