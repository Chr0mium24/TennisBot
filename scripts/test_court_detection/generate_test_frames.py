#!/usr/bin/env python3
"""Generate synthetic test frames for court line detection from multiple viewpoints.

Each test scenario produces:
  - {name}.png           : rendered frame with court lines
  - {name}_gt.json        : ground-truth data (homography, camera params, visible reference points)

Usage:
    python scripts/test_court_detection/generate_test_frames.py
    python scripts/test_court_detection/generate_test_frames.py --outdir data/test_court_frames
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from tennisbotcv_minimal.synthetic import CameraConfig, CameraProjection

COURT_WIDTH_DOUBLES = 10.97
COURT_WIDTH_SINGLES = 8.23
COURT_LENGTH = 23.77
NET_Y = 11.885
SERVICE_LINE_OFFSET = 6.40
SINGLES_LEFT_X = (COURT_WIDTH_DOUBLES - COURT_WIDTH_SINGLES) / 2
SINGLES_RIGHT_X = SINGLES_LEFT_X + COURT_WIDTH_SINGLES
CENTER_X = COURT_WIDTH_DOUBLES / 2
NEAR_SERVICE_Y = NET_Y - SERVICE_LINE_OFFSET
FAR_SERVICE_Y = NET_Y + SERVICE_LINE_OFFSET
NET_HEIGHT = 0.914

COLOR_COURT = (60, 140, 70)
COLOR_LINES = (255, 255, 255)
COLOR_NET = (180, 180, 180)
COLOR_SKY = (180, 200, 220)

REFERENCE_POINTS = [
    ("near_svc_x_center", CENTER_X, NEAR_SERVICE_Y),
    ("far_svc_x_center", CENTER_X, FAR_SERVICE_Y),
    ("near_svc_x_left_singles", SINGLES_LEFT_X, NEAR_SERVICE_Y),
    ("near_svc_x_right_singles", SINGLES_RIGHT_X, NEAR_SERVICE_Y),
    ("far_svc_x_left_singles", SINGLES_LEFT_X, FAR_SERVICE_Y),
    ("far_svc_x_right_singles", SINGLES_RIGHT_X, FAR_SERVICE_Y),
    ("near_base_x_left_doubles", 0.0, 0.0),
    ("near_base_x_left_singles", SINGLES_LEFT_X, 0.0),
    ("near_base_x_right_singles", SINGLES_RIGHT_X, 0.0),
    ("near_base_x_right_doubles", COURT_WIDTH_DOUBLES, 0.0),
    ("far_base_x_left_doubles", 0.0, COURT_LENGTH),
    ("far_base_x_left_singles", SINGLES_LEFT_X, COURT_LENGTH),
    ("far_base_x_right_singles", SINGLES_RIGHT_X, COURT_LENGTH),
    ("far_base_x_right_doubles", COURT_WIDTH_DOUBLES, COURT_LENGTH),
    ("net_x_left_doubles", 0.0, NET_Y),
    ("net_x_left_singles", SINGLES_LEFT_X, NET_Y),
    ("net_x_center", CENTER_X, NET_Y),
    ("net_x_right_singles", SINGLES_RIGHT_X, NET_Y),
    ("net_x_right_doubles", COURT_WIDTH_DOUBLES, NET_Y),
]

COURT_LINES = [
    ("near_baseline", (0.0, 0.0), (COURT_WIDTH_DOUBLES, 0.0)),
    ("far_baseline", (0.0, COURT_LENGTH), (COURT_WIDTH_DOUBLES, COURT_LENGTH)),
    ("left_doubles_sideline", (0.0, 0.0), (0.0, COURT_LENGTH)),
    ("right_doubles_sideline", (COURT_WIDTH_DOUBLES, 0.0), (COURT_WIDTH_DOUBLES, COURT_LENGTH)),
    ("left_singles_sideline", (SINGLES_LEFT_X, 0.0), (SINGLES_LEFT_X, COURT_LENGTH)),
    ("right_singles_sideline", (SINGLES_RIGHT_X, 0.0), (SINGLES_RIGHT_X, COURT_LENGTH)),
    ("near_service_line", (SINGLES_LEFT_X, NEAR_SERVICE_Y), (SINGLES_RIGHT_X, NEAR_SERVICE_Y)),
    ("far_service_line", (SINGLES_LEFT_X, FAR_SERVICE_Y), (SINGLES_RIGHT_X, FAR_SERVICE_Y)),
    ("center_service_line", (CENTER_X, NEAR_SERVICE_Y), (CENTER_X, FAR_SERVICE_Y)),
    ("net_line", (0.0, NET_Y), (COURT_WIDTH_DOUBLES, NET_Y)),
]


@dataclass
class TestScenario:
    name: str
    pos: tuple[float, float, float]
    lookat: tuple[float, float, float]
    fov_deg: float
    width: int
    height: int


SCENARIOS = [
    TestScenario("overhead", (5.485, -2.0, 18.0), (5.485, 11.885, 0.0), 60, 1280, 720),
    TestScenario("side_low", (5.485, -1.5, 1.5), (5.485, 12.0, 0.0), 70, 1280, 720),
    TestScenario("net_wide", (5.485, 10.0, 3.5), (5.485, 5.0, 0.5), 90, 1280, 720),
    TestScenario("net_medium", (5.485, 11.0, 4.0), (5.485, 6.0, 0.0), 80, 1280, 720),
    TestScenario("corner", (1.0, -1.0, 2.0), (5.485, 10.0, 0.0), 65, 1280, 720),
    TestScenario("service_near", (4.0, 7.0, 2.5), (4.5, 4.0, 0.0), 70, 1280, 720),
    TestScenario("behind_baseline", (5.485, -4.0, 3.0), (5.485, 8.0, 0.0), 50, 1280, 720),
    TestScenario("diagonal_far", (1.0, 1.0, 3.0), (6.0, 18.0, 0.0), 55, 1280, 720),
]


def compute_ground_truth_homography(cam: CameraProjection) -> np.ndarray | None:
    visible = visible_reference_points(cam)
    pixel_pts = []
    world_pts = []
    for vpt in visible:
        px, py = vpt["pixel_x"], vpt["pixel_y"]
        if -500 < px < cam.width + 500 and -500 < py < cam.height + 500:
            pixel_pts.append([px, py])
            world_pts.append([vpt["world_x"], vpt["world_y"]])
    if len(pixel_pts) < 4:
        return None
    src = np.array(pixel_pts, dtype=np.float32)
    dst = np.array(world_pts, dtype=np.float32)
    H, mask = cv2.findHomography(src, dst)
    return H


def compute_visible_lines(cam: CameraProjection, frame_w: int, frame_h: int) -> list[dict]:
    result = []
    for name, p1, p2 in COURT_LINES:
        n_samples = 200
        projected = []
        for i in range(n_samples + 1):
            t = i / n_samples
            wx = p1[0] + (p2[0] - p1[0]) * t
            wy = p1[1] + (p2[1] - p1[1]) * t
            pt = cam.project((wx, wy, 0.0))
            if pt is not None:
                projected.append((pt[0], pt[1]))
        in_frame = [(x, y) for x, y in projected if 0 <= x <= frame_w and 0 <= y <= frame_h]
        if len(in_frame) < 2:
            continue
        min_t_visible = None
        max_t_visible = None
        for i in range(n_samples + 1):
            t = i / n_samples
            wx = p1[0] + (p2[0] - p1[0]) * t
            wy = p1[1] + (p2[1] - p1[1]) * t
            pt = cam.project((wx, wy, 0.0))
            if pt is not None and 0 <= pt[0] <= frame_w and 0 <= pt[1] <= frame_h:
                if min_t_visible is None:
                    min_t_visible = t
                max_t_visible = t
        if min_t_visible is None or max_t_visible is None:
            continue
        clip_p1 = (p1[0] + (p2[0] - p1[0]) * min_t_visible, p1[1] + (p2[1] - p1[1]) * min_t_visible)
        clip_p2 = (p1[0] + (p2[0] - p1[0]) * max_t_visible, p1[1] + (p2[1] - p1[1]) * max_t_visible)
        px1 = cam.project((clip_p1[0], clip_p1[1], 0.0))
        px2 = cam.project((clip_p2[0], clip_p2[1], 0.0))
        if px1 is None or px2 is None:
            continue
        result.append({
            "name": name,
            "world_p1": list(p1),
            "world_p2": list(p2),
            "world_type": "constant_y" if abs(p2[1] - p1[1]) < 0.01 else "constant_x" if abs(p2[0] - p1[0]) < 0.01 else "diagonal",
            "pixel_clip_p1": [round(px1[0], 2), round(px1[1], 2)],
            "pixel_clip_p2": [round(px2[0], 2), round(px2[1], 2)],
            "pixel_world_p1": [round(cam.project((p1[0], p1[1], 0.0))[0], 2), round(cam.project((p1[0], p1[1], 0.0))[1], 2)] if cam.project((p1[0], p1[1], 0.0)) else None,
            "pixel_world_p2": [round(cam.project((p2[0], p2[1], 0.0))[0], 2), round(cam.project((p2[0], p2[1], 0.0))[1], 2)] if cam.project((p2[0], p2[1], 0.0)) else None,
        })
    return result


def visible_reference_points(cam: CameraProjection) -> list[dict]:
    visible = []
    for name, wx, wy in REFERENCE_POINTS:
        pt = cam.project((wx, wy, 0.0))
        if pt is not None:
            visible.append({
                "name": name,
                "world_x": wx,
                "world_y": wy,
                "pixel_x": round(pt[0], 2),
                "pixel_y": round(pt[1], 2),
            })
    return visible


def render_court_frame(cam: CameraProjection) -> np.ndarray:
    img = np.full((cam.height, cam.width, 3), COLOR_SKY, dtype=np.uint8)

    corners_3d = [
        (0.0, 0.0, 0.0),
        (COURT_WIDTH_DOUBLES, 0.0, 0.0),
        (COURT_WIDTH_DOUBLES, COURT_LENGTH, 0.0),
        (0.0, COURT_LENGTH, 0.0),
    ]
    corner_pts = []
    for c in corners_3d:
        pt = cam.project(c)
        if pt is not None:
            corner_pts.append(pt)
    if len(corner_pts) >= 4:
        pts_arr = np.array(corner_pts, dtype=np.int32)
        cv2.fillPoly(img, [pts_arr], COLOR_COURT)

    for _, p1_world, p2_world in COURT_LINES:
        a = cam.project((p1_world[0], p1_world[1], 0.0))
        b = cam.project((p2_world[0], p2_world[1], 0.0))
        if a and b:
            cv2.line(img, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), COLOR_LINES, 2)

    for base_x_factor in (0.0, 1.0):
        base = (COURT_WIDTH_DOUBLES * base_x_factor, NET_Y, 0.0)
        top = (COURT_WIDTH_DOUBLES * base_x_factor, NET_Y, NET_HEIGHT)
        p_base = cam.project(base)
        p_top = cam.project(top)
        if p_base and p_top:
            cv2.line(img, (int(p_base[0]), int(p_base[1])), (int(p_top[0]), int(p_top[1])), COLOR_NET, 2)
    ptl = cam.project((0.0, NET_Y, NET_HEIGHT))
    ptr = cam.project((COURT_WIDTH_DOUBLES, NET_Y, NET_HEIGHT))
    if ptl and ptr:
        cv2.line(img, (int(ptl[0]), int(ptl[1])), (int(ptr[0]), int(ptr[1])), COLOR_NET, 2)

    return img


def render_frame_with_line_families(
    cam: CameraProjection,
    frame: np.ndarray,
    lines: list[tuple[float, float, float, float]],
    families: list[list[int]],
    family_colors: list[tuple[int, int, int]],
) -> np.ndarray:
    vis = frame.copy()
    for fam_idx, member_indices in enumerate(families):
        color = family_colors[fam_idx % len(family_colors)]
        for li in member_indices:
            x1, y1, x2, y2 = lines[li]
            cv2.line(vis, (int(x1), int(y1)), (int(x2), int(y2)), color, 2)
    return vis


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Generate synthetic test frames for court detection")
    parser.add_argument("--outdir", default="data/test_court_frames", help="Output directory")
    args = parser.parse_args()

    outdir = REPO_ROOT / args.outdir
    outdir.mkdir(parents=True, exist_ok=True)

    print(f"Generating test frames to: {outdir}")

    for scenario in SCENARIOS:
        cam_cfg = CameraConfig(
            pos=scenario.pos,
            lookat=scenario.lookat,
            fov_deg=scenario.fov_deg,
            width=scenario.width,
            height=scenario.height,
        )
        cam = CameraProjection(cam_cfg)

        frame = render_court_frame(cam)

        frame_path = outdir / f"{scenario.name}.png"
        cv2.imwrite(str(frame_path), frame)
        print(f"  {scenario.name}: saved {frame_path}")

        H = compute_ground_truth_homography(cam)
        visible = visible_reference_points(cam)

        visible_lines = compute_visible_lines(cam, scenario.width, scenario.height)

        gt = {
            "scenario": scenario.name,
            "camera": {
                "pos": list(scenario.pos),
                "lookat": list(scenario.lookat),
                "fov_deg": scenario.fov_deg,
                "width": scenario.width,
                "height": scenario.height,
            },
            "homography_H": H.tolist() if H is not None else None,
            "visible_reference_points": visible,
            "visible_court_lines": visible_lines,
            "num_visible_ref_points": len(visible),
            "num_visible_court_lines": len(visible_lines),
        }

        gt_path = outdir / f"{scenario.name}_gt.json"
        gt_path.write_text(json.dumps(gt, indent=2), encoding="utf-8")
        print(f"  {scenario.name}: {len(visible)} visible ref points, {len(visible_lines)} visible lines")

        gt_frame = frame.copy()
        for vpt in visible:
            px, py = int(vpt["pixel_x"]), int(vpt["pixel_y"])
            if 0 <= px < scenario.width and 0 <= py < scenario.height:
                cv2.circle(gt_frame, (px, py), 5, (0, 0, 255), -1)
                cv2.putText(gt_frame, vpt["name"], (px + 5, py - 5),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.3, (0, 0, 255), 1)
        gt_viz_path = outdir / f"{scenario.name}_gt_viz.png"
        cv2.imwrite(str(gt_viz_path), gt_frame)

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())