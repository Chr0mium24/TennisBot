from __future__ import annotations

import csv
import subprocess
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


ROOT = Path.cwd()
SESSION = "session_20260527_172312_cam1"
IMAGE_DIR = ROOT / "yolo/dataset/images/cam1"
RESULT_DIR = ROOT / "yolo/runs/external_model_eval/session_20260527_172312_cam1"
VIDEO_DIR = RESULT_DIR / "videos"

FPS = 30
FULL_SIZE = (1920, 1080)
ZOOM_SIZE = (1080, 1080)
ZOOM_CROP_SIDE = 420

GT_COLOR = (50, 220, 80)
PRED_BOX_COLOR = (0, 160, 255)
PRED_POINT_COLOR = (255, 220, 0)
TEXT_COLOR = (245, 245, 245)
TEXT_BG = (18, 18, 18)
ERROR_COLOR = (40, 40, 235)


@dataclass(frozen=True)
class Box:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def cx(self) -> float:
        return (self.x1 + self.x2) / 2

    @property
    def cy(self) -> float:
        return (self.y1 + self.y2) / 2


@dataclass(frozen=True)
class Pred:
    box: Box | None = None
    point: tuple[float, float] | None = None
    score: float | None = None

    @property
    def center(self) -> tuple[float, float] | None:
        if self.box is not None:
            return self.box.cx, self.box.cy
        return self.point


class VideoWriter:
    def __init__(self, path: Path, size: tuple[int, int]) -> None:
        self.path = path
        self.size = size
        path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            f"{size[0]}x{size[1]}",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def write(self, frame: np.ndarray) -> None:
        if frame.shape[1] != self.size[0] or frame.shape[0] != self.size[1]:
            raise ValueError(f"wrong frame size for {self.path}: {frame.shape}")
        assert self.proc.stdin is not None
        self.proc.stdin.write(frame.tobytes())

    def close(self) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.close()
        code = self.proc.wait()
        if code != 0:
            raise RuntimeError(f"ffmpeg failed for {self.path}")


def parse_box(row: dict[str, str], prefix: str) -> Box | None:
    vals = [row.get(f"{prefix}_{key}", "") for key in ("x1", "y1", "x2", "y2")]
    if not all(vals):
        return None
    return Box(*(float(v) for v in vals))


def parse_pred(row: dict[str, str]) -> Pred:
    box = parse_box(row, "pred")
    point = None
    if row.get("pred_x") and row.get("pred_y"):
        point = (float(row["pred_x"]), float(row["pred_y"]))
    score = float(row["score"]) if row.get("score") else None
    return Pred(box=box, point=point, score=score)


def read_rows(name: str) -> dict[str, dict[str, str]]:
    path = RESULT_DIR / f"{name}_per_frame.csv"
    with path.open() as f:
        return {row["frame"]: row for row in csv.DictReader(f)}


def put_label(frame: np.ndarray, text: str, pos: tuple[int, int], scale: float = 0.8) -> None:
    x, y = pos
    thickness = max(1, int(round(scale * 2)))
    (w, h), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thickness)
    cv2.rectangle(frame, (x - 8, y - h - 10), (x + w + 8, y + base + 8), TEXT_BG, -1)
    cv2.putText(frame, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, TEXT_COLOR, thickness, cv2.LINE_AA)


def scale_box(box: Box, sx: float, sy: float) -> Box:
    return Box(box.x1 * sx, box.y1 * sy, box.x2 * sx, box.y2 * sy)


def draw_cross(frame: np.ndarray, point: tuple[float, float], color: tuple[int, int, int], size: int = 9, thickness: int = 2) -> None:
    x, y = int(round(point[0])), int(round(point[1]))
    cv2.line(frame, (x - size, y), (x + size, y), color, thickness, cv2.LINE_AA)
    cv2.line(frame, (x, y - size), (x, y + size), color, thickness, cv2.LINE_AA)


def draw_box(frame: np.ndarray, box: Box, color: tuple[int, int, int], thickness: int = 3) -> None:
    p1 = (int(round(box.x1)), int(round(box.y1)))
    p2 = (int(round(box.x2)), int(round(box.y2)))
    cv2.rectangle(frame, p1, p2, color, thickness, cv2.LINE_AA)
    draw_cross(frame, (box.cx, box.cy), color, size=max(5, thickness * 4), thickness=max(1, thickness - 1))


def draw_overlay(
    frame: np.ndarray,
    title: str,
    gt: Box | None,
    pred: Pred | None,
    src_size: tuple[int, int],
    show_pred: bool = True,
) -> np.ndarray:
    out_h, out_w = frame.shape[:2]
    src_w, src_h = src_size
    sx, sy = out_w / src_w, out_h / src_h
    if gt is not None:
        draw_box(frame, scale_box(gt, sx, sy), GT_COLOR, thickness=max(2, int(out_w / 640)))
    if show_pred and pred is not None:
        if pred.box is not None:
            draw_box(frame, scale_box(pred.box, sx, sy), PRED_BOX_COLOR, thickness=max(2, int(out_w / 640)))
        if pred.point is not None:
            px, py = pred.point[0] * sx, pred.point[1] * sy
            cv2.circle(frame, (int(round(px)), int(round(py))), max(7, int(out_w / 160)), PRED_POINT_COLOR, 2, cv2.LINE_AA)
            draw_cross(frame, (px, py), PRED_POINT_COLOR, size=max(8, int(out_w / 140)), thickness=2)
        if gt is not None and pred.center is not None:
            g = (int(round(gt.cx * sx)), int(round(gt.cy * sy)))
            p = (int(round(pred.center[0] * sx)), int(round(pred.center[1] * sy)))
            cv2.line(frame, g, p, ERROR_COLOR, 2, cv2.LINE_AA)

    status = []
    status.append("GT: ball" if gt is not None else "GT: none")
    if show_pred and pred is not None:
        status.append("PRED: hit" if pred.center is not None else "PRED: none")
        if pred.score is not None:
            status.append(f"score {pred.score:.2f}")
    put_label(frame, title, (22, 42), scale=0.9 if out_w >= 1000 else 0.55)
    put_label(frame, " | ".join(status), (22, 86), scale=0.7 if out_w >= 1000 else 0.45)
    return frame


def make_full_panel(image: np.ndarray, title: str, gt: Box | None, pred: Pred | None, show_pred: bool = True) -> np.ndarray:
    src_h, src_w = image.shape[:2]
    frame = cv2.resize(image, FULL_SIZE, interpolation=cv2.INTER_AREA)
    return draw_overlay(frame, title, gt, pred, (src_w, src_h), show_pred=show_pred)


def crop_around(image: np.ndarray, center: tuple[float, float], side: int) -> tuple[np.ndarray, tuple[int, int]]:
    h, w = image.shape[:2]
    half = side // 2
    cx, cy = int(round(center[0])), int(round(center[1]))
    x1 = max(0, min(w - side, cx - half))
    y1 = max(0, min(h - side, cy - half))
    return image[y1 : y1 + side, x1 : x1 + side].copy(), (x1, y1)


def make_zoom_panel(image: np.ndarray, title: str, gt: Box | None, pred: Pred | None, last_center: tuple[float, float]) -> tuple[np.ndarray, tuple[float, float]]:
    src_h, src_w = image.shape[:2]
    center = (gt.cx, gt.cy) if gt is not None else (pred.center if pred is not None and pred.center is not None else last_center)
    crop, offset = crop_around(image, center, ZOOM_CROP_SIDE)
    adjusted_gt = None
    if gt is not None:
        ox, oy = offset
        adjusted_gt = Box(gt.x1 - ox, gt.y1 - oy, gt.x2 - ox, gt.y2 - oy)
    adjusted_pred = None
    if pred is not None:
        ox, oy = offset
        adjusted_box = None
        adjusted_point = None
        if pred.box is not None:
            adjusted_box = Box(pred.box.x1 - ox, pred.box.y1 - oy, pred.box.x2 - ox, pred.box.y2 - oy)
        if pred.point is not None:
            adjusted_point = (pred.point[0] - ox, pred.point[1] - oy)
        adjusted_pred = Pred(box=adjusted_box, point=adjusted_point, score=pred.score)
    frame = cv2.resize(crop, ZOOM_SIZE, interpolation=cv2.INTER_CUBIC)
    draw_overlay(frame, f"{title} zoom", adjusted_gt, adjusted_pred, (ZOOM_CROP_SIDE, ZOOM_CROP_SIDE), show_pred=True)
    return frame, center


def make_grid(panels: list[np.ndarray]) -> np.ndarray:
    small = [cv2.resize(panel, (960, 540), interpolation=cv2.INTER_AREA) for panel in panels]
    return np.vstack([np.hstack(small[:2]), np.hstack(small[2:])])


def main() -> int:
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    rows = {
        "rjtpp_yolov8n": read_rows("rjtpp_yolov8n"),
        "folefac_rt_detr_r101": read_rows("folefac_rt_detr_r101"),
        "yastrebksv_tracknet": read_rows("yastrebksv_tracknet"),
    }
    paths = sorted(IMAGE_DIR.glob(f"{SESSION}_frame_*.jpg"))
    writers = {
        "gt": VideoWriter(VIDEO_DIR / "gt_labels_full_1080p.mp4", FULL_SIZE),
        "yolo_full": VideoWriter(VIDEO_DIR / "rjtpp_yolov8n_vs_labels_full_1080p.mp4", FULL_SIZE),
        "rtdetr_full": VideoWriter(VIDEO_DIR / "folefac_rt_detr_r101_vs_labels_full_1080p.mp4", FULL_SIZE),
        "tracknet_full": VideoWriter(VIDEO_DIR / "yastrebksv_tracknet_vs_labels_full_1080p.mp4", FULL_SIZE),
        "grid": VideoWriter(VIDEO_DIR / "all_models_vs_labels_grid_1080p.mp4", FULL_SIZE),
        "yolo_zoom": VideoWriter(VIDEO_DIR / "rjtpp_yolov8n_vs_labels_zoom_1080p.mp4", ZOOM_SIZE),
        "rtdetr_zoom": VideoWriter(VIDEO_DIR / "folefac_rt_detr_r101_vs_labels_zoom_1080p.mp4", ZOOM_SIZE),
        "tracknet_zoom": VideoWriter(VIDEO_DIR / "yastrebksv_tracknet_vs_labels_zoom_1080p.mp4", ZOOM_SIZE),
    }
    last_centers = {
        "rjtpp_yolov8n": (1920.0, 1080.0),
        "folefac_rt_detr_r101": (1920.0, 1080.0),
        "yastrebksv_tracknet": (1920.0, 1080.0),
    }
    try:
        for index, path in enumerate(paths, start=1):
            image = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if image is None:
                raise RuntimeError(f"could not read {path}")
            key = path.stem
            gt = parse_box(rows["rjtpp_yolov8n"][key], "gt")
            yolo_pred = parse_pred(rows["rjtpp_yolov8n"][key])
            rtdetr_pred = parse_pred(rows["folefac_rt_detr_r101"][key])
            tracknet_pred = parse_pred(rows["yastrebksv_tracknet"][key])

            gt_full = make_full_panel(image, "Your labels", gt, None, show_pred=False)
            yolo_full = make_full_panel(image, "RJTPP/Maxwelli YOLOv8n vs labels", gt, yolo_pred)
            rtdetr_full = make_full_panel(image, "Folefac RT-DETR R101 vs labels", gt, rtdetr_pred)
            tracknet_full = make_full_panel(image, "TrackNet heatmap point vs labels", gt, tracknet_pred)

            writers["gt"].write(gt_full)
            writers["yolo_full"].write(yolo_full)
            writers["rtdetr_full"].write(rtdetr_full)
            writers["tracknet_full"].write(tracknet_full)
            writers["grid"].write(make_grid([gt_full, yolo_full, rtdetr_full, tracknet_full]))

            yolo_zoom, last_centers["rjtpp_yolov8n"] = make_zoom_panel(
                image, "RJTPP/Maxwelli YOLOv8n", gt, yolo_pred, last_centers["rjtpp_yolov8n"]
            )
            rtdetr_zoom, last_centers["folefac_rt_detr_r101"] = make_zoom_panel(
                image, "Folefac RT-DETR R101", gt, rtdetr_pred, last_centers["folefac_rt_detr_r101"]
            )
            tracknet_zoom, last_centers["yastrebksv_tracknet"] = make_zoom_panel(
                image, "TrackNet", gt, tracknet_pred, last_centers["yastrebksv_tracknet"]
            )
            writers["yolo_zoom"].write(yolo_zoom)
            writers["rtdetr_zoom"].write(rtdetr_zoom)
            writers["tracknet_zoom"].write(tracknet_zoom)

            if index % 50 == 0 or index == len(paths):
                print(f"{index}/{len(paths)} frames")
    finally:
        for writer in writers.values():
            writer.close()
    print(f"wrote {VIDEO_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
