#!/usr/bin/env python3

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import random
import re
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.models import (
    RobustStereoBallMatchPreview,
    RobustStereoBallReport,
    RobustStereoBallScore,
    RobustStereoBallSettings,
    StereoExtrinsicsPayload,
    utc_now_iso,
)
from tennisbotcv.stereo_calib import create_stereo_calibration


LABEL_RE = re.compile(r"(?P<session>.+)_cam(?P<camera>[12])_frame_(?P<frame>\d+)\.txt$")


@dataclass(frozen=True)
class Match:
    frame_id: int
    left_xy: tuple[float, float]
    right_xy: tuple[float, float]
    source: str
    left_confidence: float = 1.0
    right_confidence: float = 1.0


@dataclass
class CandidateScore:
    rotation: np.ndarray
    translation: np.ndarray
    inlier_mask: np.ndarray
    all_angle_rms_deg: float
    inlier_angle_rms_deg: float
    all_distance_rms_m: float
    inlier_distance_rms_m: float
    all_positive_depth_ratio: float
    inlier_positive_depth_ratio: float
    inliers: int
    source: str


def run_robust_stereo_ball_calibration(args: argparse.Namespace) -> int:
    args = validate_args(args)
    rng = random.Random(args.seed)

    seed_payload = json.loads(Path(args.calibration).read_text(encoding="utf-8"))
    seed = load_seed(seed_payload)
    baseline = float(np.linalg.norm(seed["t"]))
    if baseline <= 0:
        raise ValueError("Seed calibration translation has zero baseline.")

    matches = load_matches(args, seed)
    if len(matches) < max(8, args.subset_size):
        raise ValueError(f"Need at least {max(8, args.subset_size)} stereo matches, got {len(matches)}.")

    left_norm, right_norm = undistort_match_points(matches, seed)
    seed_score = score_candidate(
        rotation=seed["R"],
        translation=seed["t"],
        left_norm=left_norm,
        right_norm=right_norm,
        inlier_angle_rad=args.inlier_angle_deg * math.pi / 180.0,
        source="seed_calibration",
    )
    best = robust_search(
        left_norm=left_norm,
        right_norm=right_norm,
        baseline=baseline,
        args=args,
        rng=rng,
    )
    refined = refine_candidate(
        candidate=best,
        left_norm=left_norm,
        right_norm=right_norm,
        baseline=baseline,
        args=args,
    )
    if better_than(refined, best):
        best = refined

    output_payload = build_report(args, matches, seed_payload, seed_score, best, baseline)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output_payload.to_json_dict(), indent=2), encoding="utf-8")

    if args.output_calibration:
        save_updated_calibration(
            seed_payload=seed_payload,
            rotation=best.rotation,
            translation=best.translation,
            output_path=Path(args.output_calibration),
            seed_score=seed_score,
            best=best,
        )

    print(f"matches={len(matches)}")
    print(
        "seed: "
        f"inliers={seed_score.inliers} "
        f"angle_rms={seed_score.inlier_angle_rms_deg:.6f}deg "
        f"ray_distance_rms={seed_score.inlier_distance_rms_m:.6f}m"
    )
    print(
        "best: "
        f"inliers={best.inliers} "
        f"angle_rms={best.inlier_angle_rms_deg:.6f}deg "
        f"ray_distance_rms={best.inlier_distance_rms_m:.6f}m "
        f"positive_depth={best.inlier_positive_depth_ratio:.3f}"
    )
    print(f"saved report={output_path}")
    if args.output_calibration:
        print(f"saved calibration={args.output_calibration}")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Robustly estimate stereo extrinsics from tennis-ball correspondences "
            "and minimize stereo ray RMS with fixed intrinsics and fixed baseline scale."
        )
    )
    parser.add_argument("--calibration", required=True, help="Seed stereo calibration JSON.")
    parser.add_argument("--output", required=True, help="Output optimization report JSON.")
    parser.add_argument("--output-calibration", default="", help="Optional updated stereo calibration JSON.")

    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--left-label-dir", help="YOLO label directory for cam1/left frames.")
    source.add_argument("--left-video", help="Left video path. Requires --right-video and models.")
    parser.add_argument("--right-label-dir", help="YOLO label directory for cam2/right frames.")
    parser.add_argument("--image-size", default="", help="Image size for YOLO labels, e.g. 3840x2160.")
    parser.add_argument("--label-session", default="", help="Optional session prefix filter for label input.")

    parser.add_argument("--right-video", default="", help="Right video path.")
    parser.add_argument("--left-model", default="", help="YOLO model for left video.")
    parser.add_argument("--right-model", default="", help="YOLO model for right video; defaults to --left-model.")
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--class-id", type=int, default=0)
    parser.add_argument("--imgsz", type=int, default=0)
    parser.add_argument("--device", default="")
    parser.add_argument("--frame-start", type=int, default=0)
    parser.add_argument("--frame-end", type=int, default=0)
    parser.add_argument("--stride", type=int, default=1)
    parser.add_argument("--max-frames", type=int, default=0)
    parser.add_argument("--right-frame-offset", type=int, default=0)
    parser.add_argument("--auto-frame-offset-search-radius", type=int, default=0)

    parser.add_argument("--iterations", type=int, default=2000)
    parser.add_argument("--subset-size", type=int, default=12)
    parser.add_argument("--essential-threshold", type=float, default=0.002)
    parser.add_argument("--inlier-angle-deg", type=float, default=0.15)
    parser.add_argument("--min-inliers", type=int, default=20)
    parser.add_argument("--refine-rounds", type=int, default=2)
    parser.add_argument("--seed", type=int, default=20260606)
    parser.add_argument("--max-pairs", type=int, default=0)
    return validate_args(parser.parse_args(argv))


def validate_args(args: argparse.Namespace) -> argparse.Namespace:
    if args.left_label_dir:
        if not args.right_label_dir:
            raise ValueError("--right-label-dir is required with --left-label-dir")
        if not args.image_size:
            raise ValueError("--image-size is required with label input")
    else:
        if not args.right_video:
            raise ValueError("--right-video is required with --left-video")
        if not args.left_model:
            raise ValueError("--left-model is required with video input")
    if args.subset_size < 8:
        raise ValueError("--subset-size must be >= 8")
    if args.iterations <= 0:
        raise ValueError("--iterations must be positive")
    return args


def load_seed(payload: dict[str, Any]) -> dict[str, np.ndarray]:
    return {
        "K1": np.asarray(payload["camera_matrix_left"], dtype=np.float64),
        "d1": np.asarray(payload["dist_coeffs_left"], dtype=np.float64),
        "K2": np.asarray(payload["camera_matrix_right"], dtype=np.float64),
        "d2": np.asarray(payload["dist_coeffs_right"], dtype=np.float64),
        "R": np.asarray(payload["rotation"], dtype=np.float64),
        "t": np.asarray(payload["translation"], dtype=np.float64).reshape(3, 1),
    }


def load_matches(args: argparse.Namespace, seed: dict[str, np.ndarray]) -> list[Match]:
    if args.left_label_dir:
        width, height = parse_image_size(args.image_size)
        if args.auto_frame_offset_search_radius > 0:
            matches = load_label_matches_with_offset_search(
                left_dir=Path(args.left_label_dir),
                right_dir=Path(args.right_label_dir),
                image_size=(width, height),
                class_id=args.class_id,
                session_filter=args.label_session,
                requested_offset=args.right_frame_offset,
                radius=args.auto_frame_offset_search_radius,
                seed=seed,
                inlier_angle_rad=args.inlier_angle_deg * math.pi / 180.0,
            )
        else:
            matches = load_label_matches(
                left_dir=Path(args.left_label_dir),
                right_dir=Path(args.right_label_dir),
                image_size=(width, height),
                class_id=args.class_id,
                session_filter=args.label_session,
                right_frame_offset=args.right_frame_offset,
            )
    else:
        matches = load_video_matches(args)
    if args.max_pairs > 0 and len(matches) > args.max_pairs:
        matches = deterministic_spread(matches, args.max_pairs)
    return matches


def parse_image_size(value: str) -> tuple[int, int]:
    parts = value.lower().replace(",", "x").split("x")
    if len(parts) != 2:
        raise ValueError(f"Invalid image size: {value}")
    width, height = int(parts[0]), int(parts[1])
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid image size: {value}")
    return width, height


def load_label_matches(
    *,
    left_dir: Path,
    right_dir: Path,
    image_size: tuple[int, int],
    class_id: int,
    session_filter: str,
    right_frame_offset: int,
) -> list[Match]:
    left = load_label_points(left_dir, image_size, class_id, session_filter)
    right = load_label_points(right_dir, image_size, class_id, session_filter)
    matches: list[Match] = []
    for key, left_xy in sorted(left.items()):
        session, frame_id = key
        right_xy = right.get((session, frame_id + right_frame_offset))
        if right_xy is None:
            continue
        matches.append(
            Match(
                frame_id=frame_id,
                left_xy=(left_xy[0], left_xy[1]),
                right_xy=(right_xy[0], right_xy[1]),
                source=f"{session}:{right_frame_offset:+d}",
            )
        )
    return matches


def load_label_matches_with_offset_search(
    *,
    left_dir: Path,
    right_dir: Path,
    image_size: tuple[int, int],
    class_id: int,
    session_filter: str,
    requested_offset: int,
    radius: int,
    seed: dict[str, np.ndarray],
    inlier_angle_rad: float,
) -> list[Match]:
    candidates: list[tuple[int, float, int, int, list[Match]]] = []
    for offset in range(requested_offset - radius, requested_offset + radius + 1):
        matches = load_label_matches(
            left_dir=left_dir,
            right_dir=right_dir,
            image_size=image_size,
            class_id=class_id,
            session_filter=session_filter,
            right_frame_offset=offset,
        )
        if len(matches) < 8:
            continue
        left_norm, right_norm = undistort_match_points(matches, seed)
        score = score_candidate(
            rotation=seed["R"],
            translation=seed["t"],
            left_norm=left_norm,
            right_norm=right_norm,
            inlier_angle_rad=inlier_angle_rad,
            source=f"seed_offset:{offset}",
        )
        candidates.append((score.inliers, -score.inlier_angle_rms_deg, len(matches), -abs(offset - requested_offset), matches))
        print(
            f"label offset {offset:+d}: matches={len(matches)} "
            f"seed_inliers={score.inliers} seed_angle_rms={score.inlier_angle_rms_deg:.6f}deg",
            flush=True,
        )
    if not candidates:
        raise RuntimeError("No label frame offset produced enough stereo matches.")
    candidates.sort(reverse=True)
    selected = candidates[0]
    selected_matches = selected[4]
    selected_offset = selected_matches[0].source.split(":")[-1] if selected_matches else str(requested_offset)
    print(f"selected label offset {selected_offset} with matches={len(selected_matches)}", flush=True)
    return selected_matches


def load_label_points(
    label_dir: Path,
    image_size: tuple[int, int],
    class_id: int,
    session_filter: str,
) -> dict[tuple[str, int], tuple[float, float, float]]:
    width, height = image_size
    points: dict[tuple[str, int], tuple[float, float, float]] = {}
    for path in sorted(label_dir.glob("*.txt")):
        match = LABEL_RE.match(path.name)
        if not match:
            continue
        session = match.group("session")
        if session_filter and session_filter not in session:
            continue
        frame_id = int(match.group("frame"))
        best = read_best_yolo_label(path, width, height, class_id)
        if best is None:
            continue
        points[(strip_camera_suffix(session), frame_id)] = best
    return points


def strip_camera_suffix(session: str) -> str:
    return re.sub(r"_cam[12]$", "", session)


def read_best_yolo_label(path: Path, width: int, height: int, class_id: int) -> tuple[float, float, float] | None:
    best: tuple[float, float, float] | None = None
    best_area = -1.0
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) < 5:
            continue
        row_class = int(float(parts[0]))
        if class_id >= 0 and row_class != class_id:
            continue
        x = float(parts[1]) * width
        y = float(parts[2]) * height
        w = max(0.0, float(parts[3]) * width)
        h = max(0.0, float(parts[4]) * height)
        area = w * h
        if area > best_area:
            best_area = area
            best = (x, y, 1.0)
    return best


def load_video_matches(args: argparse.Namespace) -> list[Match]:
    left_model = build_yolo_model(Path(args.left_model))
    right_model = build_yolo_model(Path(args.right_model or args.left_model))
    frame_ids, right_frame_ids = video_frame_ids(args)
    left_detections = detect_video_frames(
        video_path=Path(args.left_video),
        model=left_model,
        frame_ids=frame_ids,
        conf=args.confidence,
        class_id=args.class_id,
        imgsz=args.imgsz,
        device=args.device,
    )
    if args.auto_frame_offset_search_radius > 0:
        offsets = list(range(-args.auto_frame_offset_search_radius, args.auto_frame_offset_search_radius + 1))
    else:
        offsets = [args.right_frame_offset]
    right_frame_ids = sorted({frame_id + offset for frame_id in frame_ids for offset in offsets if frame_id + offset >= 0})
    right_detections = detect_video_frames(
        video_path=Path(args.right_video),
        model=right_model,
        frame_ids=right_frame_ids,
        conf=args.confidence,
        class_id=args.class_id,
        imgsz=args.imgsz,
        device=args.device,
    )
    selected_offset = choose_offset_by_detection_overlap(frame_ids, left_detections, right_detections, offsets)
    matches: list[Match] = []
    for frame_id in frame_ids:
        left = left_detections.get(frame_id)
        right = right_detections.get(frame_id + selected_offset)
        if left is None or right is None:
            continue
        matches.append(
            Match(
                frame_id=frame_id,
                left_xy=(left["x"], left["y"]),
                right_xy=(right["x"], right["y"]),
                source=f"{Path(args.left_video).name}:{selected_offset:+d}",
                left_confidence=left["confidence"],
                right_confidence=right["confidence"],
            )
        )
    return matches


def build_yolo_model(model_path: Path) -> Any:
    try:
        from ultralytics import YOLO
    except ImportError as exc:  # pragma: no cover - depends on optional package.
        raise RuntimeError("ultralytics is required for video input") from exc
    return YOLO(str(model_path))


def video_frame_ids(args: argparse.Namespace) -> tuple[list[int], list[int]]:
    cap = cv2.VideoCapture(str(args.left_video))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {args.left_video}")
    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        cap.release()
    frame_start = max(0, args.frame_start)
    frame_end = int(args.frame_end) if args.frame_end > 0 else total_frames - 1
    frame_end = min(frame_end, total_frames - 1)
    frame_ids = list(range(frame_start, frame_end + 1, max(1, args.stride)))
    if args.max_frames > 0:
        frame_ids = frame_ids[: args.max_frames]
    return frame_ids, []


def detect_video_frames(
    *,
    video_path: Path,
    model: Any,
    frame_ids: list[int],
    conf: float,
    class_id: int,
    imgsz: int,
    device: str,
) -> dict[int, dict[str, float] | None]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {video_path}")
    detections: dict[int, dict[str, float] | None] = {}
    try:
        for index, frame_id in enumerate(frame_ids, 1):
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_id)
            ok, frame = cap.read()
            detections[frame_id] = detect_best(model, frame, conf, class_id, imgsz, device) if ok else None
            if index == 1 or index % 20 == 0 or index == len(frame_ids):
                count = sum(1 for item in detections.values() if item is not None)
                print(f"{video_path.name}: detected {count}/{index} frames", flush=True)
    finally:
        cap.release()
    return detections


def detect_best(model: Any, frame: np.ndarray, conf: float, class_id: int, imgsz: int, device: str) -> dict[str, float] | None:
    kwargs: dict[str, Any] = {"source": frame, "conf": conf, "verbose": False}
    if imgsz > 0:
        kwargs["imgsz"] = imgsz
    if device:
        kwargs["device"] = device
    results = model.predict(**kwargs)
    if not results:
        return None
    boxes = getattr(results[0], "boxes", None)
    if boxes is None:
        return None
    candidates: list[dict[str, float]] = []
    for box in boxes:
        row_class = int(box.cls[0]) if getattr(box, "cls", None) is not None else -1
        if class_id >= 0 and row_class != class_id:
            continue
        confidence = float(box.conf[0])
        if confidence < conf:
            continue
        x1, y1, x2, y2 = [float(value) for value in box.xyxy[0]]
        candidates.append(
            {
                "confidence": confidence,
                "x": (x1 + x2) * 0.5,
                "y": (y1 + y2) * 0.5,
                "w": max(0.0, x2 - x1),
                "h": max(0.0, y2 - y1),
            }
        )
    if not candidates:
        return None
    return max(candidates, key=lambda item: (item["confidence"], item["w"] * item["h"]))


def choose_offset_by_detection_overlap(
    frame_ids: list[int],
    left: dict[int, dict[str, float] | None],
    right: dict[int, dict[str, float] | None],
    offsets: list[int],
) -> int:
    def key(offset: int) -> tuple[int, int]:
        pairs = sum(1 for frame_id in frame_ids if left.get(frame_id) is not None and right.get(frame_id + offset) is not None)
        return (pairs, -abs(offset))

    return max(offsets, key=key)


def deterministic_spread(matches: list[Match], count: int) -> list[Match]:
    if count >= len(matches):
        return matches
    indices = np.linspace(0, len(matches) - 1, count, dtype=int)
    return [matches[int(index)] for index in indices]


def undistort_match_points(matches: list[Match], seed: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    left_pixels = np.array([[match.left_xy] for match in matches], dtype=np.float64)
    right_pixels = np.array([[match.right_xy] for match in matches], dtype=np.float64)
    left_norm = cv2.undistortPoints(left_pixels, seed["K1"], seed["d1"]).reshape(-1, 2)
    right_norm = cv2.undistortPoints(right_pixels, seed["K2"], seed["d2"]).reshape(-1, 2)
    return left_norm, right_norm


def robust_search(
    *,
    left_norm: np.ndarray,
    right_norm: np.ndarray,
    baseline: float,
    args: argparse.Namespace,
    rng: random.Random,
) -> CandidateScore:
    best: CandidateScore | None = None
    count = left_norm.shape[0]
    all_indices = list(range(count))
    for iteration in range(args.iterations):
        subset = rng.sample(all_indices, min(args.subset_size, count))
        candidates = estimate_candidates_from_points(
            left_norm[subset],
            right_norm[subset],
            baseline=baseline,
            threshold=args.essential_threshold,
            source=f"random_subset:{iteration}",
        )
        for rotation, translation, source in candidates:
            score = score_candidate(
                rotation=rotation,
                translation=translation,
                left_norm=left_norm,
                right_norm=right_norm,
                inlier_angle_rad=args.inlier_angle_deg * math.pi / 180.0,
                source=source,
            )
            if score.inliers < args.min_inliers:
                continue
            if best is None or better_than(score, best):
                best = score
        if (iteration + 1) % 250 == 0:
            if best is None:
                print(f"ransac iteration {iteration + 1}/{args.iterations}: no candidate yet", flush=True)
            else:
                print(
                    f"ransac iteration {iteration + 1}/{args.iterations}: "
                    f"inliers={best.inliers} rms={best.inlier_angle_rms_deg:.6f}deg",
                    flush=True,
                )
    if best is None:
        raise RuntimeError("No robust stereo candidate found. Try lowering --min-inliers or increasing --inlier-angle-deg.")
    return best


def estimate_candidates_from_points(
    left_norm: np.ndarray,
    right_norm: np.ndarray,
    *,
    baseline: float,
    threshold: float,
    source: str,
) -> list[tuple[np.ndarray, np.ndarray, str]]:
    if left_norm.shape[0] < 8:
        return []
    essential, _ = cv2.findEssentialMat(
        left_norm,
        right_norm,
        cameraMatrix=np.eye(3, dtype=np.float64),
        method=cv2.RANSAC,
        prob=0.999,
        threshold=threshold,
    )
    if essential is None:
        return []
    candidates: list[tuple[np.ndarray, np.ndarray, str]] = []
    essential_blocks = np.asarray(essential, dtype=np.float64).reshape(-1, 3, 3)
    for index, block in enumerate(essential_blocks):
        try:
            _, rotation, translation_unit, _ = cv2.recoverPose(
                block,
                left_norm,
                right_norm,
                cameraMatrix=np.eye(3, dtype=np.float64),
            )
        except cv2.error:
            continue
        norm = float(np.linalg.norm(translation_unit))
        if norm <= 0:
            continue
        translation = translation_unit.reshape(3, 1) / norm * baseline
        candidates.append((rotation, translation, f"{source}:E{index}"))
    return candidates


def refine_candidate(
    *,
    candidate: CandidateScore,
    left_norm: np.ndarray,
    right_norm: np.ndarray,
    baseline: float,
    args: argparse.Namespace,
) -> CandidateScore:
    current = candidate
    for round_index in range(args.refine_rounds):
        indices = np.where(current.inlier_mask)[0]
        if len(indices) < 8:
            break
        candidates = estimate_candidates_from_points(
            left_norm[indices],
            right_norm[indices],
            baseline=baseline,
            threshold=args.essential_threshold,
            source=f"refine:{round_index}",
        )
        improved = current
        for rotation, translation, source in candidates:
            score = score_candidate(
                rotation=rotation,
                translation=translation,
                left_norm=left_norm,
                right_norm=right_norm,
                inlier_angle_rad=args.inlier_angle_deg * math.pi / 180.0,
                source=source,
            )
            if score.inliers >= args.min_inliers and better_than(score, improved):
                improved = score
        if improved is current:
            break
        current = improved
    return current


def score_candidate(
    *,
    rotation: np.ndarray,
    translation: np.ndarray,
    left_norm: np.ndarray,
    right_norm: np.ndarray,
    inlier_angle_rad: float,
    source: str,
) -> CandidateScore:
    angle_errors: list[float] = []
    distance_errors: list[float] = []
    positive_depth: list[bool] = []
    for left_xy, right_xy in zip(left_norm, right_norm):
        left_ray = unit(np.array([left_xy[0], left_xy[1], 1.0], dtype=np.float64))
        right_ray = unit(np.array([right_xy[0], right_xy[1], 1.0], dtype=np.float64))
        angle_errors.append(sym_ray_angle_error(rotation, translation, left_ray, right_ray))
        distance_errors.append(ray_distance_error(rotation, translation, left_ray, right_ray))
        positive_depth.append(has_positive_depth(rotation, translation, left_xy, right_xy))

    angle = np.asarray(angle_errors, dtype=np.float64)
    distance = np.asarray(distance_errors, dtype=np.float64)
    positive = np.asarray(positive_depth, dtype=bool)
    finite = np.isfinite(angle) & np.isfinite(distance)
    inlier_mask = finite & positive & (angle <= inlier_angle_rad)
    return CandidateScore(
        rotation=rotation,
        translation=translation,
        inlier_mask=inlier_mask,
        all_angle_rms_deg=rms_deg(angle[finite]),
        inlier_angle_rms_deg=rms_deg(angle[inlier_mask]),
        all_distance_rms_m=rms(distance[finite]),
        inlier_distance_rms_m=rms(distance[inlier_mask]),
        all_positive_depth_ratio=float(np.mean(positive[finite])) if np.any(finite) else 0.0,
        inlier_positive_depth_ratio=float(np.mean(positive[inlier_mask])) if np.any(inlier_mask) else 0.0,
        inliers=int(np.sum(inlier_mask)),
        source=source,
    )


def sym_ray_angle_error(rotation: np.ndarray, translation: np.ndarray, left_ray: np.ndarray, right_ray: np.ndarray) -> float:
    t_right = unit(translation.reshape(3))
    left_ray_right = unit(rotation @ left_ray)
    normal_right = np.cross(t_right, left_ray_right)
    right_error = angle_to_plane(right_ray, normal_right)

    right_center_left = -rotation.T @ translation.reshape(3)
    baseline_left = unit(right_center_left)
    right_ray_left = unit(rotation.T @ right_ray)
    normal_left = np.cross(baseline_left, right_ray_left)
    left_error = angle_to_plane(left_ray, normal_left)
    return math.sqrt((left_error * left_error + right_error * right_error) * 0.5)


def angle_to_plane(ray: np.ndarray, normal: np.ndarray) -> float:
    normal_norm = float(np.linalg.norm(normal))
    if normal_norm < 1e-12:
        return math.inf
    value = abs(float(np.dot(unit(ray), normal / normal_norm)))
    return math.asin(min(1.0, max(0.0, value)))


def ray_distance_error(rotation: np.ndarray, translation: np.ndarray, left_ray: np.ndarray, right_ray: np.ndarray) -> float:
    p1 = np.zeros(3, dtype=np.float64)
    d1 = unit(left_ray)
    p2 = -rotation.T @ translation.reshape(3)
    d2 = unit(rotation.T @ right_ray)
    cross = np.cross(d1, d2)
    denom = float(np.linalg.norm(cross))
    if denom < 1e-12:
        return math.inf
    return abs(float(np.dot(p2 - p1, cross))) / denom


def has_positive_depth(rotation: np.ndarray, translation: np.ndarray, left_xy: np.ndarray, right_xy: np.ndarray) -> bool:
    p1 = np.hstack([np.eye(3), np.zeros((3, 1))])
    p2 = np.hstack([rotation, translation.reshape(3, 1)])
    point_h = cv2.triangulatePoints(p1, p2, left_xy.reshape(2, 1), right_xy.reshape(2, 1)).reshape(4)
    if abs(float(point_h[3])) < 1e-12:
        return False
    point = point_h[:3] / point_h[3]
    right_point = rotation @ point.reshape(3, 1) + translation.reshape(3, 1)
    return bool(point[2] > 0 and float(right_point[2, 0]) > 0)


def unit(vector: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vector))
    if norm <= 0:
        return vector
    return vector / norm


def rms(values: np.ndarray) -> float:
    if values.size == 0:
        return math.inf
    return float(np.sqrt(np.mean(values * values)))


def rms_deg(values_rad: np.ndarray) -> float:
    value = rms(values_rad)
    return math.degrees(value) if math.isfinite(value) else math.inf


def better_than(left: CandidateScore, right: CandidateScore) -> bool:
    return (
        -left.inliers,
        left.inlier_angle_rms_deg,
        left.inlier_distance_rms_m,
        left.all_angle_rms_deg,
    ) < (
        -right.inliers,
        right.inlier_angle_rms_deg,
        right.inlier_distance_rms_m,
        right.all_angle_rms_deg,
    )


def build_report(
    args: argparse.Namespace,
    matches: list[Match],
    seed_payload: dict[str, Any],
    seed_score: CandidateScore,
    best: CandidateScore,
    baseline: float,
) -> RobustStereoBallReport:
    return RobustStereoBallReport(
        created_at=utc_now_iso(),
        method="random_subset_robust_ball_stereo_extrinsics",
        notes=(
            "Intrinsics and baseline scale are fixed from the seed calibration. "
            "The optimization estimates only relative rotation and translation direction from ball correspondences."
        ),
        seed_calibration=str(args.calibration),
        match_count=len(matches),
        baseline_m=baseline,
        settings=RobustStereoBallSettings(
            iterations=args.iterations,
            subset_size=args.subset_size,
            essential_threshold=args.essential_threshold,
            inlier_angle_deg=args.inlier_angle_deg,
            min_inliers=args.min_inliers,
            refine_rounds=args.refine_rounds,
            seed=args.seed,
            right_frame_offset=args.right_frame_offset,
            auto_frame_offset_search_radius=args.auto_frame_offset_search_radius,
            max_pairs=args.max_pairs,
        ),
        seed_score=score_payload(seed_score),
        best_score=score_payload(best),
        optimized_extrinsics=StereoExtrinsicsPayload(
            rotation=best.rotation.tolist(),
            translation=best.translation.tolist(),
        ),
        seed_extrinsics=StereoExtrinsicsPayload(
            rotation=seed_payload["rotation"],
            translation=seed_payload["translation"],
        ),
        matches_preview=[
            RobustStereoBallMatchPreview(
                frame_id=match.frame_id,
                source=match.source,
                left_xy=[round(match.left_xy[0], 3), round(match.left_xy[1], 3)],
                right_xy=[round(match.right_xy[0], 3), round(match.right_xy[1], 3)],
            )
            for match in matches[:20]
        ],
    )


def score_payload(score: CandidateScore) -> RobustStereoBallScore:
    return RobustStereoBallScore(
        source=score.source,
        inliers=score.inliers,
        all_angle_rms_deg=score.all_angle_rms_deg,
        inlier_angle_rms_deg=score.inlier_angle_rms_deg,
        all_ray_distance_rms_m=score.all_distance_rms_m,
        inlier_ray_distance_rms_m=score.inlier_distance_rms_m,
        all_positive_depth_ratio=score.all_positive_depth_ratio,
        inlier_positive_depth_ratio=score.inlier_positive_depth_ratio,
    )


def save_updated_calibration(
    *,
    seed_payload: dict[str, Any],
    rotation: np.ndarray,
    translation: np.ndarray,
    output_path: Path,
    seed_score: CandidateScore,
    best: CandidateScore,
) -> None:
    calibration = create_stereo_calibration(
        image_size=tuple(int(value) for value in seed_payload["image_size"]),
        camera_matrix_left=np.asarray(seed_payload["camera_matrix_left"], dtype=np.float64),
        dist_coeffs_left=np.asarray(seed_payload["dist_coeffs_left"], dtype=np.float64),
        camera_matrix_right=np.asarray(seed_payload["camera_matrix_right"], dtype=np.float64),
        dist_coeffs_right=np.asarray(seed_payload["dist_coeffs_right"], dtype=np.float64),
        rotation=rotation,
        translation=translation,
        essential=skew(translation.reshape(3)) @ rotation,
        fundamental=fundamental_from_extrinsics(
            rotation=rotation,
            translation=translation,
            camera_matrix_left=np.asarray(seed_payload["camera_matrix_left"], dtype=np.float64),
            camera_matrix_right=np.asarray(seed_payload["camera_matrix_right"], dtype=np.float64),
        ),
        reprojection_error_left=float(seed_payload.get("reprojection_error_left", 0.0)),
        reprojection_error_right=float(seed_payload.get("reprojection_error_right", 0.0)),
        stereo_error=best.inlier_angle_rms_deg,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    calibration.save(output_path)
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    payload["ball_robust_calibration"] = {
        "created_at": utc_now_iso(),
        "stereo_error_unit": "inlier_ray_angle_rms_deg",
        "seed_score": score_payload(seed_score).to_json_dict(),
        "best_score": score_payload(best).to_json_dict(),
    }
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def skew(vector: np.ndarray) -> np.ndarray:
    x, y, z = [float(value) for value in vector.reshape(3)]
    return np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]], dtype=np.float64)


def fundamental_from_extrinsics(
    *,
    rotation: np.ndarray,
    translation: np.ndarray,
    camera_matrix_left: np.ndarray,
    camera_matrix_right: np.ndarray,
) -> np.ndarray:
    essential = skew(translation.reshape(3)) @ rotation
    return np.linalg.inv(camera_matrix_right).T @ essential @ np.linalg.inv(camera_matrix_left)


if __name__ == "__main__":
    raise SystemExit(run_robust_stereo_ball_calibration(parse_args()))
