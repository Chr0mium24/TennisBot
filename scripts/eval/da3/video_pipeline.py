from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv_minimal.court_calib import CalibratorSpec, CourtCalibrator
from tennisbotcv_minimal.da3 import CameraParams, Da3Estimator, Projector, Visualizer
from tennisbotcv_minimal.detectors import MotionHsvBallDetector, YoloBallDetector

logger = logging.getLogger(__name__)


class Da3VideoPipeline:
    """End-to-end pipeline: video → detection → DA3 depth → 3-D world."""

    def __init__(
        self,
        video_path: str,
        model_path: str,
        pixel_points: list[tuple[float, float]],
        world_points: list[tuple[float, float]],
        *,
        detector_type: str = "yolo",
        # YOLO params
        yolo_model_path: str = "yolov8n.pt",
        yolo_confidence: float = 0.05,
        yolo_imgsz: int = 1280,
        yolo_device: str | None = "cpu",
        # MotionHSV params
        motion_hsv_confidence: float = 0.1,
        motion_hsv_hue_min: int = 25,
        motion_hsv_hue_max: int = 55,
        motion_hsv_sat_min: int = 30,
        motion_hsv_val_min: int = 90,
        motion_hsv_motion_threshold: int = 8,
        motion_hsv_blur_kernel: int = 3,
        motion_hsv_min_area: int = 2,
        motion_hsv_max_area: int = 300,
        motion_hsv_min_box: int = 2,
        motion_hsv_max_box: int = 40,
        motion_hsv_max_aspect: float = 3.0,
        motion_hsv_roi_padding: int = 20,
        motion_hsv_temporal_max_dist: int = 160,
        motion_hsv_temporal_weight: float = 0.35,
        # DA3 params
        process_res: int = 504,
        depth_aggregation: str = "median",
        device: str = "cuda",
        # Pipeline params
        output_dir: str = "reports/da3_eval",
        save_debug_video: bool = True,
        compute_world_coords: bool = True,
    ) -> None:
        self.video_path = Path(video_path)
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.save_debug_video = save_debug_video
        self.depth_aggregation = depth_aggregation
        self.compute_world_coords = compute_world_coords

        # 1. Detector
        if detector_type.lower() == "motion_hsv":
            self.detector = MotionHsvBallDetector(
                confidence_threshold=motion_hsv_confidence,
                hue_min=motion_hsv_hue_min,
                hue_max=motion_hsv_hue_max,
                saturation_min=motion_hsv_sat_min,
                value_min=motion_hsv_val_min,
                motion_threshold=motion_hsv_motion_threshold,
                motion_blur_kernel=motion_hsv_blur_kernel,
                min_area_px=motion_hsv_min_area,
                max_area_px=motion_hsv_max_area,
                min_box_size_px=motion_hsv_min_box,
                max_box_size_px=motion_hsv_max_box,
                max_aspect_ratio=motion_hsv_max_aspect,
                roi_padding_px=motion_hsv_roi_padding,
                temporal_max_distance_px=motion_hsv_temporal_max_dist,
                temporal_score_weight=motion_hsv_temporal_weight,
                roi_x_min=None,
                roi_y_min=None,
                roi_x_max=None,
                roi_y_max=None,
            )
            logger.info("Using MotionHSV ball detector")
        else:
            self.detector = YoloBallDetector(
                confidence_threshold=yolo_confidence,
                model_path=yolo_model_path,
                class_names=("sports ball", "tennis ball", "ball"),
                class_ids=(),
                imgsz=yolo_imgsz,
                device=yolo_device,
                roi_x_min=None,
                roi_y_min=None,
                roi_x_max=None,
                roi_y_max=None,
            )
            logger.info("Using YOLO ball detector (%s)", yolo_model_path)

        # 2. Depth estimator
        self.estimator = Da3Estimator(
            model_path=model_path,
            device=device,
            process_res=process_res,
            relative=False,  # metric variant by default
        )

        # 3. Court calibrator + projector (resolved once we know frame size)
        self._pixel_points = pixel_points
        self._world_points = world_points
        self._camera_params: CameraParams | None = None
        self._projector: Projector | None = None

        # 4. Visualiser
        self.visualizer = Visualizer()

        # 5. Results accumulator
        self.records: list[dict[str, Any]] = []

    # --------------------------------------------------------------------- #
    # Public run
    # --------------------------------------------------------------------- #

    def run(self) -> list[dict[str, Any]]:
        """Process the entire video and return a list of per-frame records."""
        cap = cv2.VideoCapture(str(self.video_path))
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open video: {self.video_path}")

        fps = cap.get(cv2.CAP_PROP_FPS) or 60.0
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

        # Initialise projector once we know the frame size
        if self._camera_params is None:
            self._camera_params = CameraParams(
                pixel_points=self._pixel_points,
                world_points=self._world_points,
                image_width=w,
                image_height=h,
            )
            court_calib = CourtCalibrator(
                spec=CalibratorSpec(
                    pixel_points=self._pixel_points,
                    world_points=self._world_points,
                )
            )
            self._projector = Projector(
                camera_params=self._camera_params,
                court_calibrator=court_calib,
            )
            logger.info(
                "Camera params: fx=%.1f fy=%.1f cx=%.1f cy=%.1f",
                self._camera_params.fx,
                self._camera_params.fy,
                self._camera_params.cx,
                self._camera_params.cy,
            )

        writer: cv2.VideoWriter | None = None
        if self.save_debug_video:
            out_video = self.output_dir / "debug_video.mp4"
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(str(out_video), fourcc, fps, (w, h))

        frame_id = 0
        while True:
            ret, frame_bgr = cap.read()
            if not ret:
                break
            frame_id += 1

            # Detection
            from tennisbotcv_minimal.types import FrameSample

            sample = FrameSample(
                frame_id=frame_id,
                timestamp=frame_id / fps,
                ball_x=None,
                ball_y=None,
                pixels=frame_bgr,
            )
            detections = self.detector.detect_all(sample)

            # DA3 depth (expects RGB)
            frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
            depth_result = self.estimator.infer(frame_rgb)
            depth_map = depth_result["depth"]  # (1, h_d, w_d)

            # For each detection, sample depth and back-project
            frame_records: list[dict[str, Any]] = []
            for det in detections:
                depth_value = self.estimator.depth_in_bbox(
                    depth_map,
                    det.bbox_x,
                    det.bbox_y,
                    det.bbox_w,
                    det.bbox_h,
                    method=self.depth_aggregation,
                )
                if np.isnan(depth_value):
                    continue

                record: dict[str, Any] = {
                    "frame_id": frame_id,
                    "timestamp": sample.timestamp,
                    "det_x": det.x,
                    "det_y": det.y,
                    "det_conf": det.confidence,
                    "det_bbox": [det.bbox_x, det.bbox_y, det.bbox_w, det.bbox_h],
                    "depth": float(depth_value),
                    "det_source": getattr(det, "source", "unknown"),
                }

                if self.compute_world_coords and self._projector is not None:
                    x_w, y_w, z_w = self._projector.pixel_euclidean_depth_to_world(
                        det.x, det.y, depth_value
                    )
                    record["world_x"] = x_w
                    record["world_y"] = y_w
                    record["world_z"] = z_w

                frame_records.append(record)
                self.records.append(record)

            # Visualisation
            vis = self.visualizer.overlay_depth_map(frame_bgr, depth_map, alpha=0.35)
            for rec in frame_records:
                if self.compute_world_coords:
                    vis = self.visualizer.draw_detection(
                        vis,
                        rec["det_x"],
                        rec["det_y"],
                        rec["depth"],
                        rec.get("world_x"),
                        rec.get("world_y"),
                        rec.get("world_z"),
                        confidence=rec["det_conf"],
                    )
                else:
                    vis = self.visualizer.draw_detection(
                        vis,
                        rec["det_x"],
                        rec["det_y"],
                        rec["depth"],
                        confidence=rec["det_conf"],
                    )
            vis = self.visualizer.draw_status_bar(vis, frame_id, len(frame_records))

            if writer is not None:
                writer.write(vis)

            if frame_id % 20 == 0 or frame_id == total:
                logger.info("Processed %d/%d frames (%d detections)", frame_id, total, len(frame_records))

        cap.release()
        if writer is not None:
            writer.release()
            logger.info("Debug video saved to %s", self.output_dir / "debug_video.mp4")

        return self.records
