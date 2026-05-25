from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import time

from tennisbotcv_minimal.detectors import DetectorSpec, build_detector
from tennisbotcv_minimal.logging_utils import append_jsonl, configure_logger, make_run_id, write_metrics_csv, write_run_meta
from tennisbotcv_minimal.predictor_3d import ProjectilePredictor3D
from tennisbotcv_minimal.state_estimator_3d import KalmanStateEstimator3D
from tennisbotcv_minimal.stereo_calib import StereoCalibration
from tennisbotcv_minimal.stereo_datasets import StereoDatasetSpec, StereoVideoPairDataset, build_stereo_dataset
from tennisbotcv_minimal.stereo_fusion import StereoDetectionFuser, StereoPairingSpec
from tennisbotcv_minimal.stereo_geometry import reprojection_error_px, triangulate_rectified_point
from tennisbotcv_minimal.stereo_render import StereoVideoRenderer
from tennisbotcv_minimal.stereo_types import BallObservation3D
from tennisbotcv_minimal.types import FrameSample


def run_stereo_pipeline(config: dict, repo_root: Path) -> Path:
    experiment_name = str(config["experiment_name"])
    input_config = config["input"]
    run_id = make_run_id(experiment_name)
    output_root = repo_root / str(config["output"]["root_dir"]) / run_id
    output_root.mkdir(parents=True, exist_ok=True)

    logger = configure_logger(output_root / "app.log")
    write_run_meta(
        output_root / "run_meta.yaml",
        {
            "run_id": run_id,
            "experiment_name": experiment_name,
            "input_mode": input_config["mode"],
            "left_source": input_config["left_path"],
            "right_source": input_config["right_path"],
            "operator": "codex",
            "notes": "stereo offline loop",
        },
    )

    dataset = build_stereo_dataset(
        StereoDatasetSpec(
            mode=str(input_config["mode"]),
            left_path=repo_root / str(input_config["left_path"]),
            right_path=repo_root / str(input_config["right_path"]),
            fps=float(input_config.get("fps", 0)) or None,
        )
    )
    if not isinstance(dataset, StereoVideoPairDataset):
        raise ValueError("Only stereo_video_pair is supported in the first stereo pipeline version.")

    calibration_path = repo_root / str(config["stereo"]["calibration_path"])
    calibration = StereoCalibration.load(calibration_path)
    logger.info("loaded calibration=%s image_size=%s stereo_error=%.4f", calibration_path, calibration.image_size, calibration.stereo_error)

    detector_spec = _build_yolo_detector_spec(config)
    left_detector = build_detector(detector_spec)
    right_detector = build_detector(detector_spec)

    stereo_cfg = config.get("stereo", {})
    fuser = StereoDetectionFuser(
        StereoPairingSpec(
            max_epipolar_error_px=float(stereo_cfg.get("max_epipolar_error_px", 3.0)),
            min_disparity_px=float(stereo_cfg.get("min_disparity_px", 1.0)),
            max_disparity_px=float(stereo_cfg.get("max_disparity_px", 300.0)),
            temporal_weight=float(stereo_cfg.get("temporal_weight", 0.25)),
        )
    )

    tracker_cfg = config["pipeline"].get("tracker_3d", {})
    estimator = KalmanStateEstimator3D(
        process_noise=float(tracker_cfg.get("process_noise", 1.0)),
        measurement_noise=float(tracker_cfg.get("measurement_noise", 0.05)),
        default_dt=1.0 / float(input_config.get("fps", 30.0) or 30.0),
    )
    predictor_cfg = config["pipeline"].get("predictor_3d", {})
    fps = float(input_config.get("fps", 30.0) or 30.0)
    predictor = ProjectilePredictor3D(
        horizon_frames=int(predictor_cfg.get("horizon_frames", 6)),
        fps=fps,
        gravity_mps2=float(predictor_cfg.get("gravity_mps2", 9.81)),
    )

    save_video = bool(config["render"].get("save_debug_video", False))
    renderer: StereoVideoRenderer | None = None
    metrics_rows: list[dict] = []
    total_frames = 0
    matched_frames = 0
    total_start = time.perf_counter()

    try:
        for sample in dataset.iter_samples():
            if renderer is None and save_video:
                frame_h, frame_w = sample.left_pixels.shape[:2]
                renderer = StereoVideoRenderer(output_root / "debug_video.mp4", fps, (frame_w, frame_h))

            frame_start = time.perf_counter()
            if bool(stereo_cfg.get("rectify", True)):
                left_frame, right_frame = calibration.rectify_pair(sample.left_pixels, sample.right_pixels)
            else:
                left_frame, right_frame = sample.left_pixels, sample.right_pixels

            left_sample = FrameSample(
                frame_id=sample.frame_id,
                timestamp=sample.timestamp,
                pixels=left_frame,
            )
            right_sample = FrameSample(
                frame_id=sample.frame_id,
                timestamp=sample.timestamp,
                pixels=right_frame,
            )

            left_detections = left_detector.detect_all(left_sample)
            right_detections = right_detector.detect_all(right_sample)
            match = fuser.select_match(sample.frame_id, sample.timestamp, left_detections, right_detections)

            observation: BallObservation3D | None = None
            if match is not None:
                point_3d = triangulate_rectified_point(
                    calibration.projection_left,
                    calibration.projection_right,
                    (match.left_detection.x, match.left_detection.y),
                    (match.right_detection.x, match.right_detection.y),
                )
                reproj_error = reprojection_error_px(
                    calibration.projection_left,
                    calibration.projection_right,
                    point_3d,
                    (match.left_detection.x, match.left_detection.y),
                    (match.right_detection.x, match.right_detection.y),
                )
                observation = BallObservation3D(
                    frame_id=sample.frame_id,
                    timestamp=sample.timestamp,
                    x=float(point_3d[0]),
                    y=float(point_3d[1]),
                    z=float(point_3d[2]),
                    confidence=min(match.left_detection.confidence, match.right_detection.confidence),
                    source="stereo_triangulation",
                    reprojection_error_px=reproj_error,
                )
                matched_frames += 1

            state = estimator.update(observation, sample.timestamp, sample.frame_id)
            prediction = predictor.predict(state)
            latency_ms = (time.perf_counter() - frame_start) * 1000.0
            total_frames += 1

            append_jsonl(
                output_root / "events.jsonl",
                {
                    "ts": sample.timestamp,
                    "level": "INFO",
                    "module": "stereo_pipeline",
                    "event": "stereo_frame_processed",
                    "run_id": run_id,
                    "frame_id": sample.frame_id,
                    "latency_ms": round(latency_ms, 3),
                    "left_detections": len(left_detections),
                    "right_detections": len(right_detections),
                    "matched": match is not None,
                    "epipolar_error_px": None if match is None else round(match.epipolar_error_px, 4),
                    "disparity_px": None if match is None else round(match.disparity_px, 4),
                    "reprojection_error_px": None if observation is None else round(observation.reprojection_error_px, 4),
                    "tracking_status": None if state is None else state.tracking_status,
                    "predicted": prediction is not None,
                },
            )

            if state is not None:
                append_jsonl(
                    output_root / "events.jsonl",
                    {
                        "ts": sample.timestamp,
                        "level": "INFO",
                        "module": "state_estimator_3d",
                        "event": "state3d_updated",
                        "run_id": run_id,
                        "frame_id": sample.frame_id,
                        **asdict(state),
                    },
                )

            metrics_rows.append(
                {
                    "frame_id": sample.frame_id,
                    "timestamp": round(sample.timestamp, 6),
                    "left_detections": len(left_detections),
                    "right_detections": len(right_detections),
                    "matched": int(match is not None),
                    "epipolar_error_px": "" if match is None else round(match.epipolar_error_px, 4),
                    "disparity_px": "" if match is None else round(match.disparity_px, 4),
                    "reprojection_error_px": "" if observation is None else round(observation.reprojection_error_px, 4),
                    "x3d": "" if state is None else round(state.x, 4),
                    "y3d": "" if state is None else round(state.y, 4),
                    "z3d": "" if state is None else round(state.z, 4),
                    "vx3d": "" if state is None else round(state.vx, 4),
                    "vy3d": "" if state is None else round(state.vy, 4),
                    "vz3d": "" if state is None else round(state.vz, 4),
                    "tracking_status": "" if state is None else state.tracking_status,
                    "pred_x3d": "" if prediction is None else round(prediction.x, 4),
                    "pred_y3d": "" if prediction is None else round(prediction.y, 4),
                    "pred_z3d": "" if prediction is None else round(prediction.z, 4),
                    "landing_x": "" if prediction is None or prediction.landing_x is None else round(prediction.landing_x, 4),
                    "landing_y": "" if prediction is None or prediction.landing_y is None else round(prediction.landing_y, 4),
                    "time_to_landing": "" if prediction is None or prediction.time_to_landing is None else round(prediction.time_to_landing, 4),
                    "latency_ms": round(latency_ms, 3),
                }
            )

            if renderer is not None:
                renderer.render(sample, left_frame, right_frame, match, state, prediction)

            logger.info(
                "frame=%s left=%s right=%s matched=%s state=%s pred=%s latency_ms=%.3f",
                sample.frame_id,
                len(left_detections),
                len(right_detections),
                match is not None,
                None if state is None else state.tracking_status,
                prediction is not None,
                latency_ms,
            )
    finally:
        if renderer is not None:
            renderer.release()

    total_time = time.perf_counter() - total_start
    summary_row = {
        "frame_id": "summary",
        "timestamp": "",
        "left_detections": "",
        "right_detections": "",
        "matched": matched_frames,
        "epipolar_error_px": "",
        "disparity_px": "",
        "reprojection_error_px": "",
        "x3d": "",
        "y3d": "",
        "z3d": "",
        "vx3d": "",
        "vy3d": "",
        "vz3d": "",
        "tracking_status": "",
        "pred_x3d": "",
        "pred_y3d": "",
        "pred_z3d": "",
        "landing_x": "",
        "landing_y": "",
        "time_to_landing": "",
        "latency_ms": round(sum(float(row["latency_ms"]) for row in metrics_rows) / max(len(metrics_rows), 1), 3),
        "total_frames": total_frames,
        "matched_frames": matched_frames,
        "match_rate": round(matched_frames / max(total_frames, 1), 4),
        "total_time_s": round(total_time, 3),
    }
    metrics_rows.append(summary_row)
    write_metrics_csv(output_root / "metrics.csv", metrics_rows)
    append_jsonl(
        output_root / "events.jsonl",
        {
            "ts": 0.0 if not metrics_rows else metrics_rows[-1].get("timestamp", 0.0),
            "level": "INFO",
            "module": "stereo_eval",
            "event": "stereo_summary_ready",
            "run_id": run_id,
            **summary_row,
        },
    )
    logger.info("completed frames=%s matched=%s total_time_s=%.3f", total_frames, matched_frames, total_time)
    return output_root


def _build_yolo_detector_spec(config: dict) -> DetectorSpec:
    detector_config = config["pipeline"]["detector"]
    detector_type = str(detector_config.get("type", "yolo")).strip() or "yolo"
    if detector_type != "yolo":
        raise ValueError(f"Only yolo detector configs are supported, got: {detector_type}")

    roi = detector_config.get("roi", {})
    return DetectorSpec(
        kind="yolo",
        confidence_threshold=float(detector_config.get("confidence_threshold", 0.05)),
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
