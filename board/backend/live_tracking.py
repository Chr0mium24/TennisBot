from __future__ import annotations

import logging
import math
import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

try:
    from board.backend.config import BoardConfig, CameraConfig, TrackingConfig
    from board.backend.models import (
        TrackingDetection2D,
        TrackingObservation3D,
        TrackingPrediction3D,
        TrackingSource,
        TrackingState3D,
        TrackingStatusResponse,
        TrackingTarget3D,
        Vector3,
    )
except ModuleNotFoundError:
    from config import BoardConfig, CameraConfig, TrackingConfig
    from models import (
        TrackingDetection2D,
        TrackingObservation3D,
        TrackingPrediction3D,
        TrackingSource,
        TrackingState3D,
        TrackingStatusResponse,
        TrackingTarget3D,
        Vector3,
    )
from tennisbotcv.detectors import DetectorSpec, build_detector
from tennisbotcv.state_estimator_3d import KalmanStateEstimator3D
from tennisbotcv.stereo_calib import StereoCalibration
from tennisbotcv.stereo_fusion import StereoDetectionFuser, StereoPairingSpec
from tennisbotcv.stereo_geometry import reprojection_error_px, triangulate_rectified_point
from tennisbotcv.stereo_types import BallObservation3D, BallState3D, StereoDetectionMatch
from tennisbotcv.types import Detection, FrameSample

logger = logging.getLogger(__name__)

APP_ROOT = Path(os.environ.get("TENNISBOT_APP_ROOT", "")).resolve() if os.environ.get("TENNISBOT_APP_ROOT") else None


def _default_app_root() -> Path:
    here = Path(__file__).resolve()
    if here.parent.name == "backend" and here.parent.parent.name == "board":
        return here.parents[2]
    if here.parent.name == "boardweb" and here.parent.parent.name == "src":
        return here.parents[2]
    return here.parent


APP_ROOT = APP_ROOT or _default_app_root()

_AXIS_INDEX = {"x": 0, "y": 1, "z": 2}
_UPLOAD_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class _TargetGateResult:
    target: TrackingTarget3D | None
    phase: str
    message: str
    locked: bool
    observations: int
    missing_frames: int
    reset_track: bool = False


class _FirstLandingTargetGate:
    def __init__(self, cfg: TrackingConfig) -> None:
        self._min_observations = max(1, int(cfg.target_min_observations))
        self._reset_missing_frames = max(1, int(cfg.target_reset_missing_frames))
        self._target: TrackingTarget3D | None = None
        self._observations = 0
        self._missing_frames = 0
        self._phase = "waiting"
        self._message = "waiting for ball"

    def update(
        self,
        observation: BallObservation3D | None,
        candidate: TrackingTarget3D | None,
    ) -> _TargetGateResult:
        if observation is not None:
            self._missing_frames = 0
            if self._target is None:
                self._observations += 1
                if self._observations >= self._min_observations and candidate is not None:
                    self._target = candidate
                    self._phase = "locked"
                    self._message = "first landing target locked; waiting for ball to leave frame"
                else:
                    self._phase = "tracking"
                    self._message = f"tracking first flight ({self._observations}/{self._min_observations})"
            else:
                self._phase = "locked"
                self._message = "first landing target locked; waiting for ball to leave frame"
            return self._result()

        if self._target is None and self._observations == 0:
            self._phase = "waiting"
            self._message = "waiting for ball"
            self._missing_frames = 0
            return self._result()

        self._missing_frames += 1
        if self._missing_frames >= self._reset_missing_frames:
            self.reset()
            return _TargetGateResult(
                target=None,
                phase=self._phase,
                message="ball cleared; waiting for next ball",
                locked=False,
                observations=self._observations,
                missing_frames=self._missing_frames,
                reset_track=True,
            )

        if self._target is None:
            self._phase = "tracking"
            self._message = (
                f"ball temporarily lost; reset in "
                f"{self._reset_missing_frames - self._missing_frames} frames"
            )
        else:
            self._phase = "locked"
            self._message = "first landing target locked; waiting for ball to leave frame"
        return self._result()

    def reset(self) -> None:
        self._target = None
        self._observations = 0
        self._missing_frames = 0
        self._phase = "waiting"
        self._message = "waiting for ball"

    def _result(self) -> _TargetGateResult:
        return _TargetGateResult(
            target=self._target,
            phase=self._phase,
            message=self._message,
            locked=self._target is not None,
            observations=self._observations,
            missing_frames=self._missing_frames,
        )


class LiveTrackingManager:
    def __init__(self, config: BoardConfig, on_exit: Callable[[], None] | None = None) -> None:
        self._config = config
        self._on_exit = on_exit
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._source = TrackingSource.CAMERA
        self._upload_id: str | None = None
        self._status = self._stopped_status("tracking stopped")
        self._frames: dict[str, bytes] = {}

    def start(self, source: TrackingSource | str = TrackingSource.CAMERA, upload_id: str | None = None) -> str:
        source = TrackingSource(source)
        if source == TrackingSource.UPLOAD and not upload_id:
            raise ValueError("upload_id is required for uploaded video tracking")
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return "Tracking already running"
            self._stop_event.clear()
            self._frames = {}
            self._source = source
            self._upload_id = upload_id
            self._status = TrackingStatusResponse(
                active=True,
                healthy=False,
                message="tracking starting",
                source=source,
                upload_id=upload_id,
                calibration_path=str(_resolve_repo_path(self._config.tracking.calibration_path)),
                model_path=str(_resolve_repo_path(self._config.tracking.yolo_model_path)),
            )
            self._thread = threading.Thread(target=self._run, name="board-live-tracking", daemon=True)
            self._thread.start()
        return "Tracking started"

    def stop(self, timeout: float = 4.0) -> None:
        with self._lock:
            thread = self._thread
            self._stop_event.set()
        if thread is not None:
            thread.join(timeout=timeout)
        with self._lock:
            if thread is None or not thread.is_alive():
                self._thread = None
                self._status = self._stopped_status("tracking stopped")

    def status(self) -> TrackingStatusResponse:
        with self._lock:
            return self._status.model_copy(deep=True)

    def latest_frame(self, side: str) -> bytes | None:
        with self._lock:
            return self._frames.get(side)

    def _run(self) -> None:
        capture_left: cv2.VideoCapture | None = None
        capture_right: cv2.VideoCapture | None = None
        should_release_mode = True
        with self._lock:
            source = self._source
            upload_id = self._upload_id
        try:
            cfg = self._config.tracking
            calibration_path = _resolve_repo_path(cfg.calibration_path)
            model_path = _resolve_repo_path(cfg.yolo_model_path)
            if not calibration_path.exists():
                raise RuntimeError(f"Calibration file not found: {calibration_path}")
            if not model_path.exists():
                raise RuntimeError(f"YOLO model file not found: {model_path}")

            calibration = StereoCalibration.load(calibration_path)
            target_size = _capture_size(cfg, calibration)
            if source == TrackingSource.UPLOAD:
                capture_left, capture_right = _open_upload_capture_pair(self._config, upload_id)
            else:
                capture_left = _open_capture(self._config.cameras[0], self._config.pipeline.fps, target_size, cfg)
                capture_right = _open_capture(self._config.cameras[1], self._config.pipeline.fps, target_size, cfg)

            left_map_x, left_map_y, right_map_x, right_map_y = calibration.build_rectify_maps()
            detector_spec = _detector_spec(cfg, model_path)
            left_detector = build_detector(detector_spec)
            right_detector = build_detector(detector_spec)
            fuser = StereoDetectionFuser(
                StereoPairingSpec(
                    max_epipolar_error_px=cfg.max_epipolar_error_px,
                    min_disparity_px=cfg.min_disparity_px,
                    max_disparity_px=cfg.max_disparity_px,
                    temporal_weight=cfg.temporal_weight,
                )
            )
            estimator = KalmanStateEstimator3D(
                process_noise=cfg.process_noise,
                measurement_noise=cfg.measurement_noise,
                default_dt=1.0 / max(cfg.max_fps, 1e-6),
            )
            target_gate = _FirstLandingTargetGate(cfg)

            frame_id = 0
            fps_ema = 0.0
            last_frame_start: float | None = None
            trail: deque[Vector3] = deque(maxlen=max(4, cfg.trail_points))
            self._set_status(
                TrackingStatusResponse(
                    active=True,
                    healthy=True,
                    message="tracking running",
                    source=source,
                    upload_id=upload_id,
                    coordinate_frame="rectified_left_camera",
                    calibration_path=str(calibration_path),
                    model_path=str(model_path),
                )
            )

            while not self._stop_event.is_set():
                frame_start = time.perf_counter()
                timestamp = time.time()
                ok_left, left = capture_left.read()
                ok_right, right = capture_right.read()
                if not ok_left or not ok_right or left is None or right is None:
                    if source == TrackingSource.UPLOAD:
                        self._set_status(
                            self._done_status(
                                "uploaded video finished",
                                source=source,
                                upload_id=upload_id,
                                frame_id=frame_id,
                            )
                        )
                        break
                    self._set_status(self._error_status("camera frame read failed", frame_id))
                    time.sleep(0.2)
                    continue

                left = _ensure_size(left, calibration.image_size)
                right = _ensure_size(right, calibration.image_size)
                left_rect = cv2.remap(left, left_map_x, left_map_y, cv2.INTER_LINEAR)
                right_rect = cv2.remap(right, right_map_x, right_map_y, cv2.INTER_LINEAR)

                sample_left = FrameSample(frame_id=frame_id, timestamp=timestamp, pixels=left_rect)
                sample_right = FrameSample(frame_id=frame_id, timestamp=timestamp, pixels=right_rect)
                left_detections = left_detector.detect_all(sample_left)
                right_detections = right_detector.detect_all(sample_right)
                match = fuser.select_match(frame_id, timestamp, left_detections, right_detections)
                observation = _build_observation(calibration, match) if match is not None else None
                state = estimator.update(observation, timestamp, frame_id)
                prediction = _predict_camera_frame(state, cfg)
                target_gate_result = target_gate.update(observation, _target_from_state(state, cfg))
                if target_gate_result.reset_track:
                    estimator = KalmanStateEstimator3D(
                        process_noise=cfg.process_noise,
                        measurement_noise=cfg.measurement_noise,
                        default_dt=1.0 / max(cfg.max_fps, 1e-6),
                    )
                    trail.clear()
                    state = None
                    prediction = None
                if state is not None:
                    trail.append(_vec3((state.x, state.y, state.z)))

                latency_ms = (time.perf_counter() - frame_start) * 1000.0
                if last_frame_start is not None and frame_start > last_frame_start:
                    instant_fps = 1.0 / max(frame_start - last_frame_start, 1e-6)
                    fps_ema = instant_fps if fps_ema <= 0 else fps_ema * 0.82 + instant_fps * 0.18
                last_frame_start = frame_start

                self._set_frames(
                    {
                        "left": _encode_overlay(left_rect, left_detections, match.left_detection if match else None, "LEFT"),
                        "right": _encode_overlay(right_rect, right_detections, match.right_detection if match else None, "RIGHT"),
                    }
                )
                self._set_status(
                    TrackingStatusResponse(
                        active=True,
                        healthy=True,
                        message=target_gate_result.message,
                        source=source,
                        upload_id=upload_id,
                        coordinate_frame="rectified_left_camera",
                        frame_id=frame_id,
                        timestamp=timestamp,
                        updated_at=time.time(),
                        fps=round(fps_ema, 2),
                        latency_ms=round(latency_ms, 3),
                        calibration_path=str(calibration_path),
                        model_path=str(model_path),
                        left_detections=len(left_detections),
                        right_detections=len(right_detections),
                        matched=match is not None and observation is not None,
                        left_detection=_detection_model(match.left_detection) if match else None,
                        right_detection=_detection_model(match.right_detection) if match else None,
                        observation=_observation_model(observation, match) if observation is not None and match else None,
                        state=_state_model(state),
                        prediction=prediction,
                        target=target_gate_result.target,
                        target_phase=target_gate_result.phase,
                        target_locked=target_gate_result.locked,
                        target_message=target_gate_result.message,
                        target_observations=target_gate_result.observations,
                        target_missing_frames=target_gate_result.missing_frames,
                        trail_m=list(trail),
                    )
                )

                frame_id += 1
                _sleep_for_rate(frame_start, cfg.max_fps, self._stop_event)
        except Exception as exc:
            logger.exception("Live tracking failed")
            self._set_status(self._failed_status(str(exc)))
        finally:
            if capture_left is not None:
                capture_left.release()
            if capture_right is not None:
                capture_right.release()
            with self._lock:
                self._thread = None
                if self._stop_event.is_set():
                    self._status = self._stopped_status("tracking stopped")
            if should_release_mode and not self._stop_event.is_set() and self._on_exit is not None:
                self._on_exit()

    def _set_status(self, status: TrackingStatusResponse) -> None:
        with self._lock:
            self._status = status

    def _set_frames(self, frames: dict[str, bytes]) -> None:
        with self._lock:
            self._frames.update(frames)

    def _stopped_status(self, message: str) -> TrackingStatusResponse:
        cfg = self._config.tracking
        return TrackingStatusResponse(
            active=False,
            healthy=False,
            message=message,
            source=self._source,
            upload_id=self._upload_id,
            calibration_path=str(_resolve_repo_path(cfg.calibration_path)),
            model_path=str(_resolve_repo_path(cfg.yolo_model_path)),
        )

    def _failed_status(self, message: str) -> TrackingStatusResponse:
        cfg = self._config.tracking
        return TrackingStatusResponse(
            active=False,
            healthy=False,
            message=message,
            source=self._source,
            upload_id=self._upload_id,
            updated_at=time.time(),
            calibration_path=str(_resolve_repo_path(cfg.calibration_path)),
            model_path=str(_resolve_repo_path(cfg.yolo_model_path)),
        )

    def _done_status(
        self,
        message: str,
        source: TrackingSource,
        upload_id: str | None,
        frame_id: int | None,
    ) -> TrackingStatusResponse:
        cfg = self._config.tracking
        return TrackingStatusResponse(
            active=False,
            healthy=True,
            message=message,
            source=source,
            upload_id=upload_id,
            frame_id=frame_id,
            updated_at=time.time(),
            calibration_path=str(_resolve_repo_path(cfg.calibration_path)),
            model_path=str(_resolve_repo_path(cfg.yolo_model_path)),
        )

    def _error_status(self, message: str, frame_id: int) -> TrackingStatusResponse:
        current = self.status()
        current.healthy = False
        current.message = message
        current.frame_id = frame_id
        current.updated_at = time.time()
        return current


def build_tracking_capture_pipeline(
    cam: CameraConfig,
    cfg: TrackingConfig,
    fps: int,
    image_size: tuple[int, int],
) -> str:
    width, height = image_size
    device = _camera_device(cam, cfg)
    return (
        f"v4l2src device={device} io-mode=mmap ! "
        f"video/x-raw,format=NV12,width={width},height={height},framerate={fps}/1 ! "
        "queue max-size-buffers=1 leaky=downstream ! "
        "videoconvert ! video/x-raw,format=BGR ! "
        "appsink drop=true max-buffers=1 sync=false"
    )


def _build_observation(calibration: StereoCalibration, match: StereoDetectionMatch) -> BallObservation3D | None:
    point_3d = triangulate_rectified_point(
        calibration.projection_left,
        calibration.projection_right,
        (match.left_detection.x, match.left_detection.y),
        (match.right_detection.x, match.right_detection.y),
    )
    if not np.all(np.isfinite(point_3d)) or float(point_3d[2]) <= 0.05:
        return None
    reproj_error = reprojection_error_px(
        calibration.projection_left,
        calibration.projection_right,
        point_3d,
        (match.left_detection.x, match.left_detection.y),
        (match.right_detection.x, match.right_detection.y),
    )
    return BallObservation3D(
        frame_id=match.frame_id,
        timestamp=match.timestamp,
        x=float(point_3d[0]),
        y=float(point_3d[1]),
        z=float(point_3d[2]),
        confidence=min(match.left_detection.confidence, match.right_detection.confidence),
        source="live_stereo_triangulation",
        reprojection_error_px=reproj_error,
    )


def _predict_camera_frame(state: BallState3D | None, cfg: TrackingConfig) -> TrackingPrediction3D | None:
    if state is None:
        return None
    p0 = np.array([state.x, state.y, state.z], dtype=np.float64)
    v0 = np.array([state.vx, state.vy, state.vz], dtype=np.float64)
    gravity = np.array(cfg.gravity_camera_mps2, dtype=np.float64)
    horizon = max(0.05, float(cfg.prediction_horizon_sec))
    samples = max(2, int(cfg.prediction_samples))
    points = []
    for index in range(samples):
        t = horizon * index / max(samples - 1, 1)
        point = p0 + v0 * t + 0.5 * gravity * t * t
        points.append(_vec3(point))
    return TrackingPrediction3D(
        horizon_sec=horizon,
        gravity_camera_mps2=_vec3(gravity),
        future_position_m=points[-1],
        future_points_m=points,
    )


def _target_from_state(state: BallState3D | None, cfg: TrackingConfig) -> TrackingTarget3D | None:
    if state is None:
        return None

    p0 = np.array([state.x, state.y, state.z], dtype=np.float64)
    v0 = np.array([state.vx, state.vy, state.vz], dtype=np.float64)
    gravity = np.array(cfg.gravity_camera_mps2, dtype=np.float64)
    axis = _axis_index(cfg.target_landing_axis)
    t = _solve_axis_plane_time(
        p0[axis],
        v0[axis],
        0.5 * gravity[axis],
        cfg.target_landing_value_m,
        max_time=max(0.05, float(cfg.target_max_time_sec)),
    )
    if t is None:
        return None

    camera_point = p0 + v0 * t + 0.5 * gravity * t * t
    gazebo_x = _axis_value(camera_point, cfg.target_gazebo_x_axis) * cfg.target_gazebo_x_scale + cfg.target_gazebo_x_offset_m
    gazebo_y = _axis_value(camera_point, cfg.target_gazebo_y_axis) * cfg.target_gazebo_y_scale + cfg.target_gazebo_y_offset_m
    return TrackingTarget3D(
        frame_id=state.frame_id,
        timestamp=state.timestamp,
        camera_position_m=_vec3(camera_point),
        gazebo_position_m=_vec3((gazebo_x, gazebo_y, 0.0)),
        time_to_target_sec=round(float(t), 4),
        topic=cfg.target_topic,
        target_frame_id=cfg.target_frame_id,
    )


def _solve_axis_plane_time(
    position: float,
    velocity: float,
    accel_half: float,
    plane_value: float,
    max_time: float,
) -> float | None:
    c = float(position - plane_value)
    b = float(velocity)
    a = float(accel_half)
    candidates: list[float] = []
    if abs(a) < 1e-9:
        if abs(b) > 1e-9:
            candidates.append(-c / b)
    else:
        discriminant = b * b - 4.0 * a * c
        if discriminant >= 0.0:
            sqrt_d = math.sqrt(discriminant)
            candidates.extend(((-b - sqrt_d) / (2.0 * a), (-b + sqrt_d) / (2.0 * a)))
    positive = [value for value in candidates if 0.01 <= value <= max_time]
    return min(positive) if positive else None


def _axis_index(axis: str) -> int:
    value = axis.lower()
    if value not in _AXIS_INDEX:
        raise ValueError(f"axis must be one of x, y, z: {axis}")
    return _AXIS_INDEX[value]


def _axis_value(point: np.ndarray, axis: str) -> float:
    return float(point[_axis_index(axis)])


def _detector_spec(cfg: TrackingConfig, model_path: Path) -> DetectorSpec:
    return DetectorSpec(
        confidence_threshold=cfg.confidence_threshold,
        yolo_model_path=str(model_path),
        yolo_class_names=cfg.yolo_class_names,
        yolo_class_ids=cfg.yolo_class_ids,
        yolo_imgsz=cfg.yolo_imgsz,
        yolo_device=cfg.yolo_device,
    )


def _open_capture(
    cam: CameraConfig,
    fps: int,
    image_size: tuple[int, int],
    cfg: TrackingConfig,
) -> cv2.VideoCapture:
    pipeline = build_tracking_capture_pipeline(cam, cfg, fps, image_size)
    capture = cv2.VideoCapture(pipeline, cv2.CAP_GSTREAMER)
    if capture.isOpened():
        return capture
    capture.release()

    device = _camera_device(cam, cfg)
    capture = cv2.VideoCapture(device)
    width, height = image_size
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    capture.set(cv2.CAP_PROP_FPS, fps)
    if not capture.isOpened():
        capture.release()
        raise RuntimeError(f"Cannot open tracking camera {cam.name}: {device}")
    return capture


def _open_upload_capture_pair(config: BoardConfig, upload_id: str | None) -> tuple[cv2.VideoCapture, cv2.VideoCapture]:
    left_path, right_path = _upload_pair_paths(config, upload_id)
    left = cv2.VideoCapture(str(left_path))
    right = cv2.VideoCapture(str(right_path))
    if left.isOpened() and right.isOpened():
        return left, right
    left.release()
    right.release()
    raise RuntimeError(f"Cannot open uploaded stereo videos: {left_path.name}, {right_path.name}")


def _upload_pair_paths(config: BoardConfig, upload_id: str | None) -> tuple[Path, Path]:
    if not upload_id or not _UPLOAD_ID_RE.match(upload_id):
        raise RuntimeError("Invalid tracking upload id")
    upload_dir = _resolve_repo_path(config.snapshot_dir) / "tracking_uploads" / upload_id
    left_candidates = sorted(upload_dir.glob("left.*"))
    right_candidates = sorted(upload_dir.glob("right.*"))
    if not left_candidates or not right_candidates:
        raise RuntimeError(f"Uploaded stereo pair not found: {upload_id}")
    return left_candidates[0], right_candidates[0]


def _capture_size(cfg: TrackingConfig, calibration: StereoCalibration) -> tuple[int, int]:
    if cfg.capture_width > 0 and cfg.capture_height > 0:
        return cfg.capture_width, cfg.capture_height
    return calibration.image_size


def _ensure_size(frame: np.ndarray, image_size: tuple[int, int]) -> np.ndarray:
    width, height = image_size
    if frame.shape[1] == width and frame.shape[0] == height:
        return frame
    return cv2.resize(frame, (width, height), interpolation=cv2.INTER_LINEAR)


def _camera_device(cam: CameraConfig, cfg: TrackingConfig) -> str:
    return cam.selfpath_device if cfg.source_path == "selfpath" else cam.mainpath_device


def _encode_overlay(
    image: np.ndarray,
    detections: list[Detection],
    selected: Detection | None,
    label: str,
) -> bytes:
    output = image.copy()
    for detection in detections[:6]:
        is_selected = selected is not None and detection is selected
        color = (0, 220, 255) if is_selected else (70, 210, 110)
        thickness = 3 if is_selected else 2
        x1 = int(round(detection.bbox_x))
        y1 = int(round(detection.bbox_y))
        x2 = int(round(detection.bbox_x + detection.bbox_w))
        y2 = int(round(detection.bbox_y + detection.bbox_h))
        cv2.rectangle(output, (x1, y1), (x2, y2), color, thickness)
        cv2.circle(output, (int(round(detection.x)), int(round(detection.y))), 8, color, -1, cv2.LINE_AA)
    cv2.rectangle(output, (8, 8), (138, 42), (10, 14, 20), -1)
    cv2.putText(output, label, (18, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (245, 245, 245), 2, cv2.LINE_AA)
    output = _preview_size(output)
    ok, encoded = cv2.imencode(".jpg", output, [int(cv2.IMWRITE_JPEG_QUALITY), 68])
    if not ok:
        return b""
    return encoded.tobytes()


def _preview_size(image: np.ndarray, max_width: int = 720) -> np.ndarray:
    h, w = image.shape[:2]
    if w <= max_width:
        return image
    scale = max_width / w
    return cv2.resize(image, (max_width, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)


def _detection_model(detection: Detection) -> TrackingDetection2D:
    return TrackingDetection2D(
        x=round(float(detection.x), 3),
        y=round(float(detection.y), 3),
        confidence=round(float(detection.confidence), 5),
        bbox_x=round(float(detection.bbox_x), 3),
        bbox_y=round(float(detection.bbox_y), 3),
        bbox_w=round(float(detection.bbox_w), 3),
        bbox_h=round(float(detection.bbox_h), 3),
    )


def _observation_model(observation: BallObservation3D, match: StereoDetectionMatch) -> TrackingObservation3D:
    return TrackingObservation3D(
        frame_id=observation.frame_id,
        timestamp=observation.timestamp,
        position_m=_vec3((observation.x, observation.y, observation.z)),
        confidence=round(float(observation.confidence), 5),
        reprojection_error_px=round(float(observation.reprojection_error_px), 4),
        epipolar_error_px=round(float(match.epipolar_error_px), 4),
        disparity_px=round(float(match.disparity_px), 4),
    )


def _state_model(state: BallState3D | None) -> TrackingState3D | None:
    if state is None:
        return None
    speed = math.sqrt(state.vx * state.vx + state.vy * state.vy + state.vz * state.vz)
    return TrackingState3D(
        frame_id=state.frame_id,
        timestamp=state.timestamp,
        position_m=_vec3((state.x, state.y, state.z)),
        velocity_mps=_vec3((state.vx, state.vy, state.vz)),
        speed_mps=round(speed, 4),
        confidence=round(float(state.confidence), 5),
        tracking_status=state.tracking_status,
        source=state.source,
        is_predicted_only=state.is_predicted_only,
        last_observation_age_ms=round(float(state.last_observation_age_ms), 3),
    )


def _vec3(values: tuple[float, float, float] | list[float] | np.ndarray) -> Vector3:
    return Vector3(
        x=round(float(values[0]), 5),
        y=round(float(values[1]), 5),
        z=round(float(values[2]), 5),
    )


def _resolve_repo_path(path: Path | str) -> Path:
    value = Path(path)
    if value.is_absolute():
        return value
    return APP_ROOT / value


def _sleep_for_rate(frame_start: float, max_fps: float, stop_event: threading.Event) -> None:
    if max_fps <= 0:
        return
    delay = max(0.0, 1.0 / max_fps - (time.perf_counter() - frame_start))
    if delay > 0:
        stop_event.wait(delay)
