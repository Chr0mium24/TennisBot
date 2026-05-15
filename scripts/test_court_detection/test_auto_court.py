#!/usr/bin/env python3
"""Test auto_court detector against synthetic test frames.

Usage:
    python scripts/test_court_detection/test_auto_court.py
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

from tennisbotcv_minimal.auto_court import AutoCourtDetector


def reproject_error(H: np.ndarray, pixel_pts: list, world_pts: list) -> float:
    if len(pixel_pts) < 4:
        return float("inf")
    src = np.array(pixel_pts, dtype=np.float32).reshape(-1, 1, 2)
    dst = np.array(world_pts, dtype=np.float32).reshape(-1, 1, 2)
    projected = cv2.perspectiveTransform(src, H)
    errors = []
    for i in range(len(projected)):
        dx = projected[i, 0, 0] - dst[i, 0, 0]
        dy = projected[i, 0, 1] - dst[i, 0, 1]
        errors.append(math.hypot(dx, dy))
    return sum(errors) / len(errors)


def test_scenario(name: str, test_dir: Path, outdir: Path) -> dict:
    frame_path = test_dir / f"{name}.png"
    gt_path = test_dir / f"{name}_gt.json"

    frame = cv2.imread(str(frame_path))
    if frame is None:
        return {"scenario": name, "error": "cannot read frame"}

    with open(gt_path) as f:
        gt = json.load(f)

    H_gt = np.array(gt["homography_H"], dtype=np.float64)
    if H_gt is None or H_gt.size == 0:
        return {"scenario": name, "error": "no ground truth H"}

    detector = AutoCourtDetector()
    result = detector.detect(frame)

    if result is None:
        debug = frame.copy()
        cv2.putText(debug, "DETECTION FAILED", (50, 50),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2)
        out_path = outdir / f"{name}_auto_debug.png"
        cv2.imwrite(str(out_path), debug)
        return {"scenario": name, "error": "detection_failed"}

    ref_pts = gt["visible_reference_points"]
    pixel_pts = [(p["pixel_x"], p["pixel_y"]) for p in ref_pts]
    world_pts = [(p["world_x"], p["world_y"]) for p in ref_pts]

    reproj_err = reproject_error(result.H, pixel_pts, world_pts)

    vis = detector.draw_virtual_court(frame, result.H_inv)
    for px, py in pixel_pts:
        cv2.circle(vis, (int(px), int(py)), 4, (0, 255, 0), -1)

    cv2.putText(vis, f"Score: {result.score:.2f}", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)
    cv2.putText(vis, f"Reproj: {reproj_err:.2f}m", (10, 60),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)

    n_fam_y = len(result.family_y.segments)
    n_fam_x = len(result.family_x.segments)
    cv2.putText(vis, f"Lines: {n_fam_y}Y + {n_fam_x}X", (10, 90),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)
    cv2.putText(vis, f"Cross: {result.cross_product:.1f}", (10, 120),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)

    out_path = outdir / f"{name}_auto_debug.png"
    cv2.imwrite(str(out_path), vis)

    return {
        "scenario": name,
        "score": round(result.score, 3),
        "reproj_error_m": round(reproj_err, 3),
        "num_family_y_lines": n_fam_y,
        "num_family_x_lines": n_fam_x,
        "cross_product": round(result.cross_product, 1),
        "status": "ok" if reproj_err < 2.0 else "poor" if reproj_err < 10.0 else "bad",
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Test auto court detector")
    parser.add_argument("--indir", default="data/test_court_frames")
    parser.add_argument("--outdir", default=None)
    args = parser.parse_args()

    test_dir = REPO_ROOT / args.indir
    outdir = Path(args.outir) if args.outdir else test_dir / "results"
    outdir.mkdir(parents=True, exist_ok=True)

    scenarios = [
        "overhead", "side_low", "net_wide", "net_medium",
        "corner", "service_near", "behind_baseline", "diagonal_far",
    ]

    results = []
    for name in scenarios:
        gt_path = test_dir / f"{name}_gt.json"
        if not gt_path.exists():
            print(f"  SKIP {name}: no GT file")
            continue
        print(f"Testing {name}...", end=" ", flush=True)
        r = test_scenario(name, test_dir, outdir)
        results.append(r)
        err = r.get("reproj_error_m", r.get("error", "?"))
        print(f"reproj={err}m, lines={r.get('num_family_y_lines', '?')}Y+{r.get('num_family_x_lines', '?')}X, cross={r.get('cross_product', '?')}")

    print(f"\n{'Scenario':<20} {'Score':>8} {'Reproj(m)':>10} {'Lines':>10} {'Cross':>10} {'Status':>8}")
    print("-" * 68)
    for r in results:
        name = r.get("scenario", "?")
        score = str(r.get("score", "N/A"))
        err = str(r.get("reproj_error_m", "N/A"))
        lines = f"{r.get('num_family_y_lines', '?')}Y+{r.get('num_family_x_lines', '?')}X"
        cross = str(r.get("cross_product", "N/A"))
        status = r.get("status", r.get("error", "?"))
        print(f"{name:<20} {score:>8} {err:>10} {lines:>10} {cross:>10} {status:>8}")

    ok = sum(1 for r in results if r.get("status") == "ok")
    total = len(results)
    print(f"\n{ok}/{total} scenarios passed (< 2m reproj error)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())