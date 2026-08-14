from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import cv2
import numpy as np
import torch
from ultralytics import YOLO


ROOT = Path.cwd()
SESSION = "session_20260527_172312_cam1"
IMAGE_DIR = ROOT / "yolo/dataset/images/cam1"
LABEL_DIR = ROOT / "yolo/dataset/labels/cam1"
RUN_DIR = ROOT / "yolo/runs/external_model_eval"
MODEL_DIR = RUN_DIR / "models"
OUT_DIR = RUN_DIR / "session_20260527_172312_cam1"
YOLO_IMGSZ = 3840
YOLO_TILE_IMGSZ = 1920
YOLO_TILE_WIDTH = 2048
YOLO_TILE_HEIGHT = 1216
TRACKNET_BATCH = 2
CONF_THRES = 0.05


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

    @property
    def w(self) -> float:
        return max(0.0, self.x2 - self.x1)

    @property
    def h(self) -> float:
        return max(0.0, self.y2 - self.y1)

    @property
    def area(self) -> float:
        return self.w * self.h


@dataclass
class Prediction:
    kind: str
    box: Box | None = None
    point: tuple[float, float] | None = None
    score: float | None = None
    note: str = ""


def image_paths() -> list[Path]:
    return sorted(IMAGE_DIR.glob(f"{SESSION}_frame_*.jpg"))


def frame_id(path: Path) -> str:
    return path.stem


def read_gt(label_path: Path, width: int, height: int) -> Box | None:
    if not label_path.exists():
        return None
    text = label_path.read_text().strip()
    if not text:
        return None
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        _, xc, yc, bw, bh = parts[:5]
        xc_f = float(xc) * width
        yc_f = float(yc) * height
        bw_f = float(bw) * width
        bh_f = float(bh) * height
        return Box(
            x1=xc_f - bw_f / 2,
            y1=yc_f - bh_f / 2,
            x2=xc_f + bw_f / 2,
            y2=yc_f + bh_f / 2,
        )
    return None


def iou(a: Box | None, b: Box | None) -> float | None:
    if a is None or b is None:
        return None
    ix1 = max(a.x1, b.x1)
    iy1 = max(a.y1, b.y1)
    ix2 = min(a.x2, b.x2)
    iy2 = min(a.y2, b.y2)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    union = a.area + b.area - inter
    if union <= 0:
        return 0.0
    return inter / union


def center_error(gt: Box | None, pred: Prediction | None) -> float | None:
    if gt is None or pred is None:
        return None
    if pred.box is not None:
        px, py = pred.box.cx, pred.box.cy
    elif pred.point is not None:
        px, py = pred.point
    else:
        return None
    return math.hypot(px - gt.cx, py - gt.cy)


def point_inside(gt: Box | None, pred: Prediction | None) -> bool | None:
    if gt is None or pred is None:
        return None
    if pred.box is not None:
        px, py = pred.box.cx, pred.box.cy
    elif pred.point is not None:
        px, py = pred.point
    else:
        return None
    return gt.x1 <= px <= gt.x2 and gt.y1 <= py <= gt.y2


def batched(items: list[Path], size: int) -> Iterable[list[Path]]:
    for idx in range(0, len(items), size):
        yield items[idx : idx + size]


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def make_tiles(image: np.ndarray) -> list[tuple[np.ndarray, int, int]]:
    height, width = image.shape[:2]
    tile_w = min(width, YOLO_TILE_WIDTH)
    tile_h = min(height, YOLO_TILE_HEIGHT)
    xs = [0] if tile_w == width else [0, width - tile_w]
    ys = [0] if tile_h == height else [0, height - tile_h]
    tiles = []
    for y in ys:
        for x in xs:
            tiles.append((image[y : y + tile_h, x : x + tile_w].copy(), x, y))
    return tiles


def run_yolo(name: str, weights: Path, paths: list[Path]) -> dict[str, Prediction]:
    print(f"[{name}] loading {weights}", flush=True)
    model = YOLO(str(weights))
    device = 0 if torch.cuda.is_available() else "cpu"
    preds: dict[str, Prediction] = {}
    start = time.time()
    for index, path in enumerate(paths, start=1):
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if image is None:
            raise RuntimeError(f"could not read {path}")
        tiles = make_tiles(image)
        results = model.predict(
            source=[tile for tile, _, _ in tiles],
            imgsz=YOLO_TILE_IMGSZ,
            conf=CONF_THRES,
            iou=0.5,
            max_det=5,
            batch=1,
            device=device,
            half=torch.cuda.is_available(),
            stream=False,
            verbose=False,
        )
        best: Prediction | None = None
        for result, (_, offset_x, offset_y) in zip(results, tiles, strict=True):
            if result.boxes is None or len(result.boxes) == 0:
                continue
            xyxy = result.boxes.xyxy.detach().cpu().numpy()
            confs = result.boxes.conf.detach().cpu().numpy()
            for box_xyxy, conf in zip(xyxy, confs, strict=True):
                x1, y1, x2, y2 = map(float, box_xyxy)
                pred = Prediction(
                    kind="box",
                    box=Box(x1=x1 + offset_x, y1=y1 + offset_y, x2=x2 + offset_x, y2=y2 + offset_y),
                    score=float(conf),
                )
                if best is None or (pred.score or 0) > (best.score or 0):
                    best = pred
        preds[frame_id(path)] = best or Prediction(kind="box")
        if index % 50 == 0 or index == len(paths):
            print(f"[{name}] {index}/{len(paths)} frames", flush=True)
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    print(f"[{name}] done in {time.time() - start:.1f}s", flush=True)
    return preds


def run_rt_detr(name: str, model_path: Path, paths: list[Path]) -> dict[str, Prediction]:
    print(f"[{name}] loading {model_path}", flush=True)
    from transformers import AutoImageProcessor, AutoModelForObjectDetection

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    processor = AutoImageProcessor.from_pretrained(model_path, local_files_only=True)
    model = AutoModelForObjectDetection.from_pretrained(model_path, local_files_only=True)
    model.to(device)
    model.eval()

    preds: dict[str, Prediction] = {}
    start = time.time()
    with torch.no_grad():
        for batch_paths in batched(paths, 8):
            images = []
            target_sizes = []
            for path in batch_paths:
                bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
                if bgr is None:
                    raise RuntimeError(f"could not read {path}")
                h, w = bgr.shape[:2]
                images.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                target_sizes.append((h, w))
            inputs = processor(images=images, return_tensors="pt").to(device)
            outputs = model(**inputs)
            detections = processor.post_process_object_detection(
                outputs,
                threshold=CONF_THRES,
                target_sizes=torch.tensor(target_sizes, device=device),
            )
            for path, det in zip(batch_paths, detections, strict=True):
                if len(det["scores"]) == 0:
                    preds[frame_id(path)] = Prediction(kind="box")
                    continue
                best_idx = int(torch.argmax(det["scores"]).item())
                x1, y1, x2, y2 = [float(v) for v in det["boxes"][best_idx].detach().cpu().tolist()]
                preds[frame_id(path)] = Prediction(
                    kind="box",
                    box=Box(x1=x1, y1=y1, x2=x2, y2=y2),
                    score=float(det["scores"][best_idx].detach().cpu().item()),
                )
    del model
    del processor
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    print(f"[{name}] done in {time.time() - start:.1f}s", flush=True)
    return preds


def heatmap_to_point(class_map: np.ndarray, width: int, height: int) -> tuple[float, float, float] | None:
    heatmap = np.clip(class_map, 0, 255).astype(np.uint8)
    max_val = int(heatmap.max())
    if max_val < 128:
        return None
    _, mask = cv2.threshold(heatmap, 127, 255, cv2.THRESH_BINARY)
    mask = cv2.medianBlur(mask, 3)
    circles = cv2.HoughCircles(
        mask,
        cv2.HOUGH_GRADIENT,
        dp=1,
        minDist=1,
        param1=50,
        param2=2,
        minRadius=1,
        maxRadius=10,
    )
    if circles is not None and len(circles[0]) > 0:
        candidates = circles[0]
        best_circle = max(
            candidates,
            key=lambda c: int(heatmap[min(heatmap.shape[0] - 1, max(0, int(round(c[1])))), min(heatmap.shape[1] - 1, max(0, int(round(c[0]))))]),
        )
        x_small, y_small = float(best_circle[0]), float(best_circle[1])
        score = int(heatmap[int(round(y_small)), int(round(x_small))]) / 255.0
    else:
        _, score_raw, _, max_loc = cv2.minMaxLoc(heatmap)
        x_small, y_small = max_loc
        score = float(score_raw) / 255.0
    return x_small * width / 640.0, y_small * height / 360.0, score


def run_tracknet(name: str, weights: Path, paths: list[Path]) -> dict[str, Prediction]:
    print(f"[{name}] loading {weights}", flush=True)
    tracknet_dir = RUN_DIR / "third_party/TrackNet"
    sys.path.insert(0, str(tracknet_dir))
    from model import BallTrackerNet

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    model = BallTrackerNet()
    state = torch.load(weights, map_location="cpu")
    model.load_state_dict(state)
    model.to(device)
    model.eval()

    preds = {frame_id(p): Prediction(kind="point", note="needs previous two frames") for p in paths}
    frames: list[np.ndarray] = []
    for path in paths:
        bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if bgr is None:
            raise RuntimeError(f"could not read {path}")
        frames.append(bgr)
    height, width = frames[0].shape[:2]

    start = time.time()
    batch_tensors: list[np.ndarray] = []
    batch_indices: list[int] = []
    with torch.no_grad():
        for idx in range(2, len(frames)):
            current = cv2.resize(frames[idx], (640, 360))
            prev = cv2.resize(frames[idx - 1], (640, 360))
            preprev = cv2.resize(frames[idx - 2], (640, 360))
            stacked = np.concatenate((current, prev, preprev), axis=2).astype(np.float32) / 255.0
            batch_tensors.append(np.rollaxis(stacked, 2, 0))
            batch_indices.append(idx)
            if len(batch_tensors) == TRACKNET_BATCH or idx == len(frames) - 1:
                inp = torch.from_numpy(np.stack(batch_tensors)).float().to(device)
                out = model(inp)
                class_maps = out.argmax(dim=1).detach().cpu().numpy().reshape((-1, 360, 640))
                for frame_index, class_map in zip(batch_indices, class_maps, strict=True):
                    point = heatmap_to_point(class_map, width, height)
                    if point is None:
                        preds[frame_id(paths[frame_index])] = Prediction(kind="point")
                    else:
                        x, y, score = point
                        preds[frame_id(paths[frame_index])] = Prediction(kind="point", point=(x, y), score=score)
                batch_tensors.clear()
                batch_indices.clear()
    del model
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    print(f"[{name}] done in {time.time() - start:.1f}s", flush=True)
    return preds


def summarize(name: str, kind: str, paths: list[Path], gts: dict[str, Box | None], preds: dict[str, Prediction]) -> dict[str, object]:
    rows = []
    gt_pos = 0
    gt_neg = 0
    pred_pos = 0
    pred_on_gt = 0
    fp_on_neg = 0
    fn = 0
    tp_iou50 = 0
    inside = 0
    center_errors = []
    ious = []

    for path in paths:
        key = frame_id(path)
        gt = gts[key]
        pred = preds.get(key, Prediction(kind=kind))
        has_gt = gt is not None
        has_pred = pred.box is not None or pred.point is not None
        if has_gt:
            gt_pos += 1
        else:
            gt_neg += 1
        if has_pred:
            pred_pos += 1
        if has_gt and has_pred:
            pred_on_gt += 1
            err = center_error(gt, pred)
            if err is not None:
                center_errors.append(err)
            pin = point_inside(gt, pred)
            if pin:
                inside += 1
            iv = iou(gt, pred.box) if pred.box is not None else None
            if iv is not None:
                ious.append(iv)
                if iv >= 0.5:
                    tp_iou50 += 1
        elif has_gt and not has_pred:
            fn += 1
        elif not has_gt and has_pred:
            fp_on_neg += 1

        iv = iou(gt, pred.box) if pred.box is not None else None
        err = center_error(gt, pred)
        rows.append(
            {
                "frame": key,
                "gt_present": int(has_gt),
                "pred_present": int(has_pred),
                "score": "" if pred.score is None else f"{pred.score:.6f}",
                "gt_x1": "" if gt is None else f"{gt.x1:.2f}",
                "gt_y1": "" if gt is None else f"{gt.y1:.2f}",
                "gt_x2": "" if gt is None else f"{gt.x2:.2f}",
                "gt_y2": "" if gt is None else f"{gt.y2:.2f}",
                "pred_x1": "" if pred.box is None else f"{pred.box.x1:.2f}",
                "pred_y1": "" if pred.box is None else f"{pred.box.y1:.2f}",
                "pred_x2": "" if pred.box is None else f"{pred.box.x2:.2f}",
                "pred_y2": "" if pred.box is None else f"{pred.box.y2:.2f}",
                "pred_x": "" if pred.point is None else f"{pred.point[0]:.2f}",
                "pred_y": "" if pred.point is None else f"{pred.point[1]:.2f}",
                "iou": "" if iv is None else f"{iv:.6f}",
                "center_error_px": "" if err is None else f"{err:.3f}",
                "pred_center_inside_gt": "" if point_inside(gt, pred) is None else int(bool(point_inside(gt, pred))),
                "note": pred.note,
            }
        )

    mean_err = float(np.mean(center_errors)) if center_errors else None
    med_err = float(np.median(center_errors)) if center_errors else None
    mean_iou = float(np.mean(ious)) if ious else None
    hit20 = sum(1 for e in center_errors if e <= 20)
    hit40 = sum(1 for e in center_errors if e <= 40)
    hit80 = sum(1 for e in center_errors if e <= 80)
    return {
        "model": name,
        "kind": kind,
        "frames": len(paths),
        "gt_positive": gt_pos,
        "gt_negative": gt_neg,
        "pred_positive": pred_pos,
        "matched_gt_pred": pred_on_gt,
        "false_positive_on_negative": fp_on_neg,
        "false_negative": fn,
        "iou50_true_positive": tp_iou50 if kind == "box" else None,
        "precision_iou50": tp_iou50 / pred_pos if kind == "box" and pred_pos else None,
        "recall_iou50": tp_iou50 / gt_pos if kind == "box" and gt_pos else None,
        "mean_iou_on_gt_pred": mean_iou,
        "mean_center_error_px": mean_err,
        "median_center_error_px": med_err,
        "center_inside_gt_rate": inside / pred_on_gt if pred_on_gt else None,
        "center_hit_20px_rate": hit20 / gt_pos if gt_pos else None,
        "center_hit_40px_rate": hit40 / gt_pos if gt_pos else None,
        "center_hit_80px_rate": hit80 / gt_pos if gt_pos else None,
        "rows": rows,
    }


def write_summary_csv(summaries: list[dict[str, object]], path: Path) -> None:
    fields = [
        "model",
        "kind",
        "frames",
        "gt_positive",
        "gt_negative",
        "pred_positive",
        "matched_gt_pred",
        "false_positive_on_negative",
        "false_negative",
        "iou50_true_positive",
        "precision_iou50",
        "recall_iou50",
        "mean_iou_on_gt_pred",
        "mean_center_error_px",
        "median_center_error_px",
        "center_inside_gt_rate",
        "center_hit_20px_rate",
        "center_hit_40px_rate",
        "center_hit_80px_rate",
    ]
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for summary in summaries:
            writer.writerow({field: summary.get(field) for field in fields})


def write_rows_csv(summary: dict[str, object], path: Path) -> None:
    rows = summary["rows"]
    if not rows:
        return
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    paths = image_paths()
    if not paths:
        raise SystemExit(f"No images found for {SESSION}")
    sample = cv2.imread(str(paths[0]), cv2.IMREAD_COLOR)
    if sample is None:
        raise SystemExit(f"Could not read {paths[0]}")
    height, width = sample.shape[:2]
    gts = {frame_id(path): read_gt(LABEL_DIR / f"{path.stem}.txt", width, height) for path in paths}
    print(f"frames={len(paths)} gt_positive={sum(v is not None for v in gts.values())} gt_negative={sum(v is None for v in gts.values())}", flush=True)

    rjtpp_weights = MODEL_DIR / "RJTPP__tennis-ball-detection/best.pt"
    maxwelli_weights = MODEL_DIR / "Maxwelli__tennis-ball-detection/best.pt"
    model_specs = [
        ("rjtpp_yolov8n", "box", rjtpp_weights, lambda: run_yolo("rjtpp_yolov8n", rjtpp_weights, paths)),
        ("maxwelli_yolov8n", "box", maxwelli_weights, lambda: run_yolo("maxwelli_yolov8n", maxwelli_weights, paths)),
        ("folefac_rt_detr_r101", "box", lambda: run_rt_detr("folefac_rt_detr_r101", MODEL_DIR / "Folefac__rdetr-resnet-101-tennis-ball", paths)),
        ("yastrebksv_tracknet", "point", lambda: run_tracknet("yastrebksv_tracknet", MODEL_DIR / "yastrebksv__TrackNet/tracknet_weights.pth", paths)),
    ]

    skipped = {
        "sebastian_detr": "Downloaded, but repo contains a base DetrModel/checkpoint without trained object-detection heads.",
    }
    summaries = []
    cached_preds: dict[str, dict[str, Prediction]] = {}
    for spec in model_specs:
        if len(spec) == 4:
            name, kind, weights, runner = spec
            if name == "maxwelli_yolov8n" and "rjtpp_yolov8n" in cached_preds and file_sha256(weights) == file_sha256(rjtpp_weights):
                print(f"[{name}] weights identical to rjtpp_yolov8n; reusing predictions", flush=True)
                preds = cached_preds["rjtpp_yolov8n"]
            else:
                preds = runner()
        else:
            name, kind, runner = spec
            preds = runner()
        cached_preds[name] = preds
        summary = summarize(name, kind, paths, gts, preds)
        summaries.append(summary)
        write_rows_csv(summary, OUT_DIR / f"{name}_per_frame.csv")
        compact = {k: v for k, v in summary.items() if k != "rows"}
        print(json.dumps(compact, indent=2), flush=True)

    write_summary_csv(summaries, OUT_DIR / "summary.csv")
    with (OUT_DIR / "summary.json").open("w") as f:
        json.dump([{k: v for k, v in s.items() if k != "rows"} for s in summaries], f, indent=2)
    with (OUT_DIR / "skipped.json").open("w") as f:
        json.dump(skipped, f, indent=2)
    print(f"wrote {OUT_DIR}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
