from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

from .detect_gui import DEFAULT_MODEL, Detection, YoloDetector, draw_detections, put
from .roi_tracking import CropWindow, RoiTrackConfig, StatefulRoiTracker


def add_detect_video_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = subparsers.add_parser(
        "detect-video",
        help="读取视频文件并导出带 YOLO 检测框的视频。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("source", type=Path, help="输入视频文件")
    parser.add_argument("--output", type=Path, default=None, help="输出视频路径；默认写到输入视频旁边")
    parser.add_argument("--overwrite", action="store_true", help="允许覆盖已有输出文件")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL, help="YOLO .pt 模型路径")
    parser.add_argument("--conf", type=float, default=0.05, help="置信度阈值")
    parser.add_argument("--iou", type=float, default=0.5, help="NMS IoU 阈值")
    parser.add_argument("--imgsz", type=int, default=1280, help="YOLO 推理输入尺寸")
    parser.add_argument("--max-detections", type=int, default=6, help="每帧最大检测数")
    parser.add_argument("--device", default=None, help="Ultralytics 设备，例如 cpu、0 或 0,1")
    parser.add_argument("--class-id", type=int, default=0, help="要绘制的类别 id；-1 表示全部类别")
    parser.add_argument("--tile", action="store_true", help="对 4K 小球使用 tiled YOLO 推理")
    parser.add_argument("--tile-width", type=int, default=2048, help="tiled 推理切片宽度")
    parser.add_argument("--tile-height", type=int, default=1216, help="tiled 推理切片高度")
    parser.add_argument("--tile-overlap", type=int, default=160, help="切片重叠像素")
    parser.add_argument(
        "--active-y-margin-ratio",
        type=float,
        default=0.0,
        help="上下各忽略多少比例高度；0.2 表示只检测中间 60%%，水平保持全宽",
    )
    parser.add_argument(
        "--track-roi",
        action="store_true",
        help="先用全图/固定 tile 搜索，锁定后以上一帧检出点为中心裁 ROI 推理",
    )
    parser.add_argument("--roi-width", type=int, default=0, help="LOCKED ROI 宽度；0 表示复用 --tile-width")
    parser.add_argument("--roi-height", type=int, default=0, help="LOCKED ROI 高度；0 表示复用 --tile-height")
    parser.add_argument("--roi-imgsz", type=int, default=0, help="LOCKED ROI 的 YOLO imgsz；0 表示复用 --imgsz")
    parser.add_argument(
        "--roi-expanded-width",
        type=int,
        default=0,
        help="miss/靠边后的扩展 ROI 宽度；0 表示 ROI 宽度的 4/3",
    )
    parser.add_argument(
        "--roi-expanded-height",
        type=int,
        default=0,
        help="miss/靠边后的扩展 ROI 高度；0 表示 ROI 高度的 4/3",
    )
    parser.add_argument("--roi-lost-after-misses", type=int, default=3, help="连续 miss 多少帧后回到 SEARCH")
    parser.add_argument("--roi-expand-after-misses", type=int, default=1, help="连续 miss 多少帧后先扩窗")
    parser.add_argument("--roi-edge-margin-ratio", type=float, default=0.20, help="检测靠 ROI 边缘多少比例内则下一帧扩窗")
    parser.add_argument("--roi-velocity-alpha", type=float, default=0.60, help="像素速度 EMA 权重")
    parser.add_argument("--roi-min-lock-confidence", type=float, default=0.05, help="用于锁定/更新 ROI 的最低置信度")
    parser.add_argument("--roi-distance-score-weight", type=float, default=0.35, help="LOCKED 时检测离预测中心越远的打分惩罚")
    parser.add_argument("--roi-max-update-distance-ratio", type=float, default=0.50, help="超过窗口对角线该比例的大跳变需确认")
    parser.add_argument("--roi-candidate-confirmation-frames", type=int, default=2, help="LOCKED 大跳变候选需要连续确认的帧数")
    parser.add_argument("--roi-acquire-confirmation-frames", type=int, default=1, help="SEARCH 获取锁定需要连续确认的帧数")
    parser.add_argument("--roi-candidate-match-distance-ratio", type=float, default=0.20, help="候选连续确认时允许的中心距离比例")
    parser.add_argument("--fourcc", default="mp4v", help="输出视频 FOURCC")
    parser.add_argument("--limit-frames", type=int, default=0, help="最多处理多少帧；0 表示全部")
    parser.add_argument("--stride", type=int, default=1, help="每隔多少帧跑一次 YOLO；跳过帧复用最近检测框")
    parser.add_argument(
        "--no-status-overlay",
        action="store_true",
        help="不绘制左上角状态信息，只保留检测框",
    )
    parser.add_argument("--dry-run", action="store_true", help="只打印解析后的配置，不打开视频或模型")
    parser.set_defaults(func=cmd_detect_video)


def cmd_detect_video(args: argparse.Namespace) -> int:
    try:
        return _cmd_detect_video(args)
    except (FileExistsError, FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _cmd_detect_video(args: argparse.Namespace) -> int:
    source = args.source.expanduser()
    model = args.model.expanduser()
    output = output_path(args.source, args.output)
    validate_args(args, output)
    if args.dry_run:
        print("detect_video=dry-run")
        print(f"source={source}")
        print(f"output={output}")
        print(f"model={model}")
        print(f"tile={args.tile} imgsz={args.imgsz} stride={args.stride}")
        print(f"active_y_margin_ratio={args.active_y_margin_ratio:g}")
        if args.track_roi:
            roi_config = build_roi_track_config(args)
            print(
                "track_roi=True "
                f"roi={roi_config.roi_width}x{roi_config.roi_height} "
                f"expanded={roi_config.expanded_width}x{roi_config.expanded_height} "
                f"roi_imgsz={roi_config.roi_imgsz}"
            )
        else:
            print("track_roi=False")
        print(f"fourcc={args.fourcc} overwrite={args.overwrite}")
        return 0

    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError(
            "opencv-python is required for detect-video. Run with "
            "`uv run --extra detect tennisbot-yolo detect-video ...`."
        ) from exc

    output.parent.mkdir(parents=True, exist_ok=True)
    capture = cv2.VideoCapture(str(source))
    if not capture.isOpened():
        raise RuntimeError(f"cannot open source video: {source}")

    writer: Any | None = None
    started = time.perf_counter()
    frames_written = 0
    detection_runs = 0
    total_detections = 0
    detected_frames = 0
    roi_mode_counts = {
        "search": 0,
        "roi": 0,
        "expanded": 0,
        "acquired": 0,
        "lost": 0,
        "updates": 0,
    }
    try:
        first_frame = read_frame(capture)
        if first_frame is None:
            raise RuntimeError(f"source video has no readable frames: {source}")

        height, width = first_frame.shape[:2]
        fps = capture.get(cv2.CAP_PROP_FPS)
        if fps <= 0.0:
            fps = 30.0
        active_y1, active_y2 = active_y_bounds(height, args.active_y_margin_ratio)
        writer = cv2.VideoWriter(
            str(output),
            cv2.VideoWriter_fourcc(*args.fourcc),
            fps,
            (int(width), int(height)),
        )
        if not writer.isOpened():
            raise RuntimeError(f"cannot open output video writer: {output}")

        detector = YoloDetector(
            model,
            confidence_threshold=args.conf,
            iou_threshold=args.iou,
            imgsz=args.imgsz,
            max_detections=args.max_detections,
            device=args.device,
            class_id=None if args.class_id < 0 else args.class_id,
            tile=args.tile,
            tile_width=args.tile_width,
            tile_height=args.tile_height,
            tile_overlap=args.tile_overlap,
        )
        roi_config = build_roi_track_config(args) if args.track_roi else None
        roi_detector = (
            YoloDetector(
                model,
                confidence_threshold=args.conf,
                iou_threshold=args.iou,
                imgsz=roi_config.roi_imgsz,
                max_detections=args.max_detections,
                device=args.device,
                class_id=None if args.class_id < 0 else args.class_id,
                tile=False,
                tile_width=args.tile_width,
                tile_height=args.tile_height,
                tile_overlap=args.tile_overlap,
            )
            if roi_config is not None
            else None
        )
        tracker = StatefulRoiTracker(roi_config) if roi_config is not None else None

        last_detections = []
        last_window: CropWindow | None = None
        last_track_status: str | None = None
        frame = first_frame
        frame_index = 0
        while frame is not None:
            if frame_index % args.stride == 0 or not last_detections:
                if tracker is not None and roi_detector is not None:
                    (
                        last_detections,
                        last_window,
                        last_track_status,
                    ) = detect_with_stateful_roi(
                        frame,
                        search_detector=detector,
                        roi_detector=roi_detector,
                        tracker=tracker,
                        active_y1=active_y1,
                        active_y2=active_y2,
                        frame_width=width,
                        mode_counts=roi_mode_counts,
                    )
                else:
                    detection_frame = frame[active_y1:active_y2, :].copy()
                    last_detections = offset_detections(
                        detector.detect([detection_frame])[0],
                        y_offset=active_y1,
                    )
                    last_window = None
                    last_track_status = None
                detection_runs += 1
            total_detections += len(last_detections)
            if last_detections:
                detected_frames += 1

            annotated = frame.copy()
            draw_detections(annotated, last_detections)
            if last_window is not None:
                draw_roi_window(annotated, last_window)
            if not args.no_status_overlay:
                draw_status_overlay(
                    annotated,
                    frame_index=frame_index,
                    detections=len(last_detections),
                    model_path=model,
                    mode=detect_mode_label(args, last_track_status),
                    imgsz=args.imgsz,
                    stride=args.stride,
                )
            writer.write(annotated)
            frames_written += 1

            if args.limit_frames > 0 and frames_written >= args.limit_frames:
                break
            frame = read_frame(capture)
            frame_index += 1
    finally:
        capture.release()
        if writer is not None:
            writer.release()

    elapsed = max(time.perf_counter() - started, 1e-6)
    print(f"output={output}")
    print(f"frames={frames_written}")
    print(f"detection_runs={detection_runs}")
    print(f"detected_frames={detected_frames}")
    print(f"detected_frame_rate={detected_frames / max(frames_written, 1):.3f}")
    print(f"avg_detections_per_frame={total_detections / max(frames_written, 1):.3f}")
    if args.track_roi:
        print(f"track_search_frames={roi_mode_counts['search']}")
        print(f"track_roi_frames={roi_mode_counts['roi']}")
        print(f"track_expanded_frames={roi_mode_counts['expanded']}")
        print(f"track_acquired={roi_mode_counts['acquired']}")
        print(f"track_lost={roi_mode_counts['lost']}")
        print(f"track_updates={roi_mode_counts['updates']}")
    print(f"elapsed_s={elapsed:.2f}")
    return 0


def output_path(source: Path, output: Path | None) -> Path:
    if output is not None:
        return output.expanduser()
    return source.expanduser().with_name(f"{source.stem}_yolo_boxes.mp4")


def validate_args(args: argparse.Namespace, output: Path) -> None:
    for name in ("imgsz", "max_detections", "tile_width", "tile_height", "stride"):
        if getattr(args, name) <= 0:
            raise ValueError(f"--{name.replace('_', '-')} must be positive")
    for name in (
        "roi_width",
        "roi_height",
        "roi_imgsz",
        "roi_expanded_width",
        "roi_expanded_height",
    ):
        if getattr(args, name) < 0:
            raise ValueError(f"--{name.replace('_', '-')} must be non-negative")
    if args.limit_frames < 0:
        raise ValueError("--limit-frames must be non-negative")
    if args.tile_overlap < 0:
        raise ValueError("--tile-overlap must be non-negative")
    if not 0.0 <= args.active_y_margin_ratio < 0.5:
        raise ValueError("--active-y-margin-ratio must be in [0, 0.5)")
    if len(args.fourcc) != 4:
        raise ValueError("--fourcc must contain exactly four characters, for example mp4v")
    if args.track_roi:
        build_roi_track_config(args)
    if args.dry_run:
        return

    source = args.source.expanduser()
    if not source.is_file():
        raise FileNotFoundError(source)
    if source.stat().st_size <= 0:
        raise ValueError(f"source video is empty: {source}")
    if not args.model.expanduser().is_file():
        raise FileNotFoundError(args.model)
    if output.expanduser().resolve() == source.resolve():
        raise ValueError("output video must not overwrite the source video")
    if output.exists() and not args.overwrite:
        raise FileExistsError(f"output already exists, pass --overwrite to replace it: {output}")


def read_frame(capture: Any) -> Any | None:
    ok, frame = capture.read()
    return frame if ok else None


def active_y_bounds(height: int, margin_ratio: float) -> tuple[int, int]:
    margin = int(round(height * margin_ratio))
    y1 = min(max(0, margin), height - 1)
    y2 = max(y1 + 1, height - margin)
    return y1, min(height, y2)


def build_roi_track_config(args: argparse.Namespace) -> RoiTrackConfig:
    roi_width = auto_dimension(args.roi_width, args.tile_width)
    roi_height = auto_dimension(args.roi_height, args.tile_height)
    roi_imgsz = auto_dimension(args.roi_imgsz, args.imgsz)
    expanded_width = auto_dimension(args.roi_expanded_width, int(round(roi_width * 4.0 / 3.0)))
    expanded_height = auto_dimension(args.roi_expanded_height, int(round(roi_height * 4.0 / 3.0)))
    return RoiTrackConfig(
        roi_width=roi_width,
        roi_height=roi_height,
        expanded_width=expanded_width,
        expanded_height=expanded_height,
        search_imgsz=args.imgsz,
        roi_imgsz=roi_imgsz,
        lost_after_misses=args.roi_lost_after_misses,
        expand_after_misses=args.roi_expand_after_misses,
        edge_margin_ratio=args.roi_edge_margin_ratio,
        velocity_alpha=args.roi_velocity_alpha,
        min_lock_confidence=args.roi_min_lock_confidence,
        distance_score_weight=args.roi_distance_score_weight,
        max_update_distance_ratio=args.roi_max_update_distance_ratio,
        candidate_confirmation_frames=args.roi_candidate_confirmation_frames,
        acquire_confirmation_frames=args.roi_acquire_confirmation_frames,
        candidate_match_distance_ratio=args.roi_candidate_match_distance_ratio,
    )


def auto_dimension(value: int, fallback: int) -> int:
    return fallback if value == 0 else value


def detect_with_stateful_roi(
    frame: Any,
    *,
    search_detector: YoloDetector,
    roi_detector: YoloDetector,
    tracker: StatefulRoiTracker,
    active_y1: int,
    active_y2: int,
    frame_width: int,
    mode_counts: dict[str, int],
) -> tuple[list[Detection], CropWindow, str]:
    active_frame = frame[active_y1:active_y2, :]
    active_height = active_y2 - active_y1
    window = tracker.window(frame_width, active_height)
    mode_counts[window.mode] += 1
    if window.expanded:
        mode_counts["expanded"] += 1

    if window.mode == "search":
        local_detections = search_detector.detect([active_frame.copy()])[0]
    else:
        crop = active_frame[window.y1 : window.y2, window.x1 : window.x2].copy()
        local_detections = offset_detections(
            roi_detector.detect([crop])[0],
            x_offset=window.x1,
            y_offset=window.y1,
        )

    update = tracker.update(local_detections, frame_width=frame_width, frame_height=active_height, window=window)
    if update.acquired:
        mode_counts["acquired"] += 1
    if update.lost:
        mode_counts["lost"] += 1
    if update.detection_used:
        mode_counts["updates"] += 1

    full_window = CropWindow(
        mode=window.mode,
        x1=window.x1,
        y1=window.y1 + active_y1,
        x2=window.x2,
        y2=window.y2 + active_y1,
        imgsz=window.imgsz,
        expanded=window.expanded,
    )
    full_detections = offset_detections(local_detections, y_offset=active_y1)
    status = f"{window.mode}{'+expanded' if window.expanded else ''} miss={update.miss_count}"
    return full_detections, full_window, status


def offset_detections(detections: list[Detection], *, x_offset: int = 0, y_offset: int = 0) -> list[Detection]:
    if x_offset == 0 and y_offset == 0:
        return detections
    return [
        Detection(
            x1=detection.x1 + x_offset,
            y1=detection.y1 + y_offset,
            x2=detection.x2 + x_offset,
            y2=detection.y2 + y_offset,
            confidence=detection.confidence,
            class_id=detection.class_id,
        )
        for detection in detections
    ]


def draw_roi_window(frame: Any, window: CropWindow) -> None:
    if window.mode != "roi":
        return

    import cv2

    color = (30, 220, 255) if window.expanded else (80, 255, 120)
    cv2.rectangle(frame, (window.x1, window.y1), (window.x2, window.y2), color, 2)
    put(
        frame,
        f"ROI {window.width}x{window.height} imgsz={window.imgsz}",
        window.x1 + 10,
        max(24, window.y1 - 10),
        0.55,
        color,
        2,
    )


def detect_mode_label(args: argparse.Namespace, track_status: str | None) -> str:
    if track_status is not None:
        return f"track-roi {track_status}"
    return "tile" if args.tile else "full"


def draw_status_overlay(
    frame: Any,
    *,
    frame_index: int,
    detections: int,
    model_path: Path,
    mode: str,
    imgsz: int,
    stride: int,
) -> None:
    import cv2

    width = min(frame.shape[1], 520)
    cv2.rectangle(frame, (0, 0), (width, 108), (18, 22, 26), -1)
    put(frame, "YOLO Detect Video", 16, 30, 0.78, (245, 245, 245), 2)
    put(frame, f"frame {frame_index}  detections {detections}", 16, 58, 0.55, (80, 220, 255), 2)
    put(
        frame,
        f"model {model_path.name}  {mode} imgsz={imgsz} stride={stride}",
        16,
        86,
        0.48,
        (180, 190, 200),
        1,
    )
