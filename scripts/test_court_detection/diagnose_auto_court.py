#!/usr/bin/env python3
"""Diagnose line detection on synthetic test frames.

Shows what Canny+HoughLinesP detects, how clustering works,
what intersections are found, and compares to ground truth.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from tennisbotcv_minimal.auto_court import (
    AutoCourtDetector, LineSegment, LineFamily, CONSTANT_Y_VALUES, CONSTANT_X_VALUES,
    COURT_LINES_WORLD, CANNY_LOW, CANNY_HIGH, HOUGH_THRESHOLD, HOUGH_MIN_LENGTH,
    HOUGH_MAX_GAP, CLUSTER_ANGLE_TOL_DEG,
)


def diagnose_scenario(name: str, test_dir: Path, outdir: Path) -> dict:
    frame_path = test_dir / f"{name}.png"
    gt_path = test_dir / f"{name}_gt.json"

    frame = cv2.imread(str(frame_path))
    with open(gt_path) as f:
        gt = json.load(f)

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, CANNY_LOW, CANNY_HIGH)

    det = AutoCourtDetector()
    segments = det._detect_segments(edges)
    print(f"\n{name}: frame={frame.shape}, edges={np.count_nonzero(edges)} px, segments={len(segments)}")

    for s in segments[:20]:
        angle_deg = math.degrees(s.angle_rad)
        print(f"  seg: ({s.start[0]:.0f},{s.start[1]:.0f})-({s.end[0]:.0f},{s.end[1]:.0f}) len={s.length:.0f} angle={angle_deg:.1f}°")

    families = det._cluster_by_angle(segments)
    if families is None:
        print(f"  FAIL: could not cluster into 2 families")
        return {"scenario": name, "error": "no_clusters"}

    for i, fam in enumerate(families):
        mean_deg = math.degrees(fam.mean_angle())
        print(f"  Family {i}: {len(fam.segments)} lines, mean_angle={mean_deg:.1f}°")
        for s in fam.segments:
            print(f"    ({s.start[0]:.0f},{s.start[1]:.0f})-({s.end[0]:.0f},{s.end[1]:.0f})")

    # Test detection
    result = det.detect(frame)
    if result is None:
        print(f"  FAIL: detection returned None")
        return {"scenario": name, "error": "detection_failed"}

    H_gt = np.array(gt["homography_H"], dtype=np.float64)
    ref_pts = gt["visible_reference_points"]
    pixel_pts = [(p["pixel_x"], p["pixel_y"]) for p in ref_pts]
    world_pts = [(p["world_x"], p["world_y"]) for p in ref_pts]

    src = np.array(pixel_pts, dtype=np.float32)
    projected = cv2.perspectiveTransform(src.reshape(-1, 1, 2), result.H)
    errors = []
    for i in range(len(projected)):
        dx = projected[i, 0, 0] - world_pts[i][0]
        dy = projected[i, 0, 1] - world_pts[i][1]
        errors.append(math.hypot(dx, dy))
    mean_err = sum(errors) / len(errors) if errors else float("inf")
    max_err = max(errors) if errors else float("inf")

    print(f"  OK: score={result.score:.2f}, mean_reproj_err={mean_err:.2f}m, max_reproj_err={max_err:.2f}m")
    print(f"  Family Y labels: {result.family_y.world_labels if hasattr(result.family_y, 'world_labels') else '?'}")
    print(f"  Family X labels: {result.family_x.world_labels if hasattr(result.family_x, 'world_labels') else '?'}")

    vis = det.draw_virtual_court(frame, result.H_inv)
    for px, py in pixel_pts[:4]:
        cv2.circle(vis, (int(px), int(py)), 5, (0, 255, 0), -1)

    out_path = outdir / f"{name}_auto_debug.png"
    cv2.imwrite(str(out_path), vis)

    return {"scenario": name, "mean_err": mean_err, "max_err": max_err, "score": result.score}


def main() -> int:
    scenarios = ["overhead", "side_low", "corner", "behind_baseline", "diagonal_far"]
    test_dir = REPO_ROOT / "data/test_court_frames"
    outdir = test_dir / "results"
    outdir.mkdir(parents=True, exist_ok=True)

    for name in scenarios:
        if not (test_dir / f"{name}.png").exists():
            continue
        diagnose_scenario(name, test_dir, outdir)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())