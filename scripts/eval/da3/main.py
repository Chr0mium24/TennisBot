#!/usr/bin/env python3
"""Entry point for DA3 depth-based 3-D evaluation.

Usage example::

    python -m scripts.eval.da3.main \
        --config configs/experiments/record_video_da3.yaml \
        --model models/da3/DA3METRIC-LARGE
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import yaml

from scripts.eval.da3.reporter import Reporter
from scripts.eval.da3.video_pipeline import Da3VideoPipeline

logger = logging.getLogger("da3_eval")


def _setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
        datefmt="%H:%M:%S",
    )


def _load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate DA3 depth on a tennis video")
    parser.add_argument("--config", required=True, help="Path to experiment YAML")
    parser.add_argument("--model", required=True, help="Path to DA3 model directory")
    parser.add_argument("--output-dir", default="reports/da3_eval", help="Output directory")
    parser.add_argument("--save-video", action="store_true", default=True, help="Write debug video")
    parser.add_argument("--no-save-video", dest="save_video", action="store_false", help="Skip debug video")
    parser.add_argument("--yolo-device", default="cpu", help="YOLO inference device")
    parser.add_argument("--da3-device", default="cuda", help="DA3 inference device")
    parser.add_argument("--depth-agg", default="median", choices=["median", "mean", "min", "max", "centre"])
    args = parser.parse_args(argv)

    _setup_logging()
    config = _load_config(args.config)

    video_path = config["input"]["path"]
    fps = config["input"].get("fps", 60.0)

    pixel_points = [tuple(p) for p in config["court"]["pixel_points"]]
    world_points = [tuple(p) for p in config["court"]["world_points"]]

    # Resolve detector configuration
    det_cfg = config.get("pipeline", {}).get("detector", {})
    detector_type = det_cfg.get("type", "yolo")

    # Build detector kwargs
    detector_kwargs: dict[str, Any] = {"detector_type": detector_type}
    if detector_type.lower() == "motion_hsv":
        detector_kwargs.update({
            "motion_hsv_confidence": det_cfg.get("confidence_threshold", 0.1),
            "motion_hsv_hue_min": det_cfg.get("hue_min", 25),
            "motion_hsv_hue_max": det_cfg.get("hue_max", 55),
            "motion_hsv_sat_min": det_cfg.get("saturation_min", 30),
            "motion_hsv_val_min": det_cfg.get("value_min", 90),
            "motion_hsv_motion_threshold": det_cfg.get("motion_threshold", 8),
            "motion_hsv_blur_kernel": det_cfg.get("motion_blur_kernel", 3),
            "motion_hsv_min_area": det_cfg.get("min_area_px", 2),
            "motion_hsv_max_area": det_cfg.get("max_area_px", 300),
            "motion_hsv_min_box": det_cfg.get("min_box_size_px", 2),
            "motion_hsv_max_box": det_cfg.get("max_box_size_px", 40),
            "motion_hsv_max_aspect": det_cfg.get("max_aspect_ratio", 3.0),
            "motion_hsv_roi_padding": det_cfg.get("roi_padding_px", 20),
            "motion_hsv_temporal_max_dist": det_cfg.get("temporal_max_distance_px", 160),
            "motion_hsv_temporal_weight": det_cfg.get("temporal_score_weight", 0.35),
        })
    else:
        detector_kwargs.update({
            "yolo_model_path": det_cfg.get("model_path", "yolov8n.pt"),
            "yolo_confidence": det_cfg.get("confidence_threshold", 0.05),
            "yolo_imgsz": det_cfg.get("imgsz", 1280),
        })

    pipeline = Da3VideoPipeline(
        video_path=video_path,
        model_path=args.model,
        pixel_points=pixel_points,
        world_points=world_points,
        yolo_device=args.yolo_device,
        process_res=config.get("da3", {}).get("process_res", 504),
        depth_aggregation=args.depth_agg,
        output_dir=args.output_dir,
        save_debug_video=args.save_video,
        device=args.da3_device,
        compute_world_coords=config.get("court", {}).get("compute_world_coords", True),
        **detector_kwargs,
    )

    records = pipeline.run()

    reporter = Reporter(records, output_dir=args.output_dir)
    report_path = reporter.generate()

    print(f"\n✅ Done. Report: {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
