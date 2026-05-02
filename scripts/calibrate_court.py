#!/usr/bin/env python3
"""Interactive court calibration tool.

Click on known ground points in a video frame, enter their real-world
coordinates, and produce a YAML snippet for your experiment config.

Usage:
    python scripts/calibrate_court.py --video data/videos/match.mp4 [--output court.yaml]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

GRID_STEP = 2.0
MAX_DISPLAY_WIDTH = 1400
MAX_DISPLAY_HEIGHT = 900
MARKER_RADIUS = 6
FONT = cv2.FONT_HERSHEY_SIMPLEX
FONT_SCALE = 0.5


class CalibrationSession:
    def __init__(self, video_path: Path, output_path: Path | None = None) -> None:
        self.video_path = video_path
        self.output_path = output_path
        self.pixel_points: list[tuple[int, int]] = []
        self.world_points: list[tuple[float, float]] = []
        self.base_frame: np.ndarray | None = None
        self.overlay: np.ndarray | None = None
        self.homography: np.ndarray | None = None
        self.window_name = "Court Calibration — LClick=add  u=undo  r=reset  s=save  q=quit"
        self._scale = 1.0

    def run(self) -> int:
        cap = cv2.VideoCapture(str(self.video_path))
        if not cap.isOpened():
            print(f"ERROR: cannot open {self.video_path}")
            return 1

        ret, frame = cap.read()
        cap.release()
        if not ret:
            print("ERROR: cannot read first video frame")
            return 1

        h, w = frame.shape[:2]
        self._scale = min(MAX_DISPLAY_WIDTH / w, MAX_DISPLAY_HEIGHT / h, 1.0)
        if self._scale < 1.0:
            frame = cv2.resize(frame, (int(w * self._scale), int(h * self._scale)))

        self.base_frame = frame.copy()
        self.overlay = frame.copy()

        cv2.namedWindow(self.window_name, cv2.WINDOW_NORMAL)
        cv2.setMouseCallback(self.window_name, self._on_click)

        print("\n=== Court Calibration Tool ===")
        print("Instructions:")
        print("  1. Click on a KNOWN ground point in the video frame")
        print("  2. Enter its real-world coordinates when prompted (e.g. 5.485, 11.885)")
        print("  3. Repeat for 4+ points (more = better)")
        print("  4. Grid overlay appears after 4 points — verify it aligns with court lines")
        print("  Keys:  u=undo  r=reset  s=save YAML  q=quit\n")

        while True:
            cv2.imshow(self.window_name, self.overlay)
            key = cv2.waitKey(20) & 0xFF
            if key == ord("q"):
                break
            if key == ord("u") and self.pixel_points:
                self.pixel_points.pop()
                self.world_points.pop()
                print(f"  Undid last point. {len(self.pixel_points)} remaining.")
                self._recompute()
                self._redraw()
            if key == ord("r"):
                self.pixel_points.clear()
                self.world_points.clear()
                self.homography = None
                print("  Reset all points.")
                self._redraw()
            if key == ord("s") and len(self.pixel_points) >= 4:
                self._save_yaml()

        cv2.destroyAllWindows()
        return 0

    def _on_click(self, event: int, x: int, y: int, _flags: int, _param: object) -> None:
        if event != cv2.EVENT_LBUTTONDOWN:
            return

        px = int(x / self._scale)
        py = int(y / self._scale)

        self.pixel_points.append((px, py))
        cv2.circle(self.overlay, (x, y), MARKER_RADIUS, (0, 0, 255), -1)
        cv2.putText(
            self.overlay, str(len(self.pixel_points)),
            (x + 10, y - 6), FONT, FONT_SCALE, (0, 0, 255), 2,
        )

        while True:
            raw = input(f"  Point {len(self.pixel_points)} world coords (x, y meters): ").strip()
            try:
                parts = [p.strip() for p in raw.replace(",", " ").split()]
                if len(parts) != 2:
                    raise ValueError
                wx = float(parts[0])
                wy = float(parts[1])
                self.world_points.append((wx, wy))
                break
            except (ValueError, IndexError):
                print("    Invalid format. Use 'x, y' (e.g., '5.485, 11.885')")

        self._recompute()
        self._redraw()

    def _recompute(self) -> None:
        if len(self.pixel_points) < 4:
            self.homography = None
            return
        src = np.array([list(p) for p in self.pixel_points], dtype=np.float32)
        dst = np.array([list(p) for p in self.world_points], dtype=np.float32)
        H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)
        if H is not None and mask is not None:
            inlier_count = int(mask.sum())
            print(f"  Homography computed ({inlier_count}/{len(src)} inliers)")
        self.homography = H

    def _redraw(self) -> None:
        assert self.base_frame is not None
        self.overlay = self.base_frame.copy()

        for i, (px, py) in enumerate(self.pixel_points):
            sx = int(px * self._scale)
            sy = int(py * self._scale)
            cv2.circle(self.overlay, (sx, sy), MARKER_RADIUS, (0, 0, 255), -1)
            cv2.putText(
                self.overlay, str(i + 1), (sx + 10, sy - 6),
                FONT, FONT_SCALE, (0, 0, 255), 2,
            )

        if self.homography is not None:
            self._draw_grid()

    def _draw_grid(self) -> None:
        assert self.base_frame is not None
        h, w = self.base_frame.shape[:2]

        world_xs = [p[0] for p in self.world_points]
        world_ys = [p[1] for p in self.world_points]
        wx_min, wx_max = min(world_xs) - 2.0, max(world_xs) + 2.0
        wy_min, wy_max = min(world_ys) - 2.0, max(world_ys) + 2.0

        H_inv = np.linalg.inv(self.homography)
        color = (0, 200, 0)

        def _to_px(wx: float, wy: float) -> tuple[int, int]:
            pt = np.array([[[wx, wy]]], dtype=np.float32)
            p = cv2.perspectiveTransform(pt, H_inv)
            return int(p[0, 0, 0] * self._scale), int(p[0, 0, 1] * self._scale)

        wx = wx_min
        while wx <= wx_max:
            pts = []
            wy = wy_min
            while wy <= wy_max:
                pts.append(_to_px(wx, wy))
                wy += 0.5
            for i in range(1, len(pts)):
                if (0 <= pts[i - 1][0] < w * self._scale and 0 <= pts[i - 1][1] < h * self._scale
                        and 0 <= pts[i][0] < w * self._scale and 0 <= pts[i][1] < h * self._scale):
                    cv2.line(self.overlay, pts[i - 1], pts[i], color, 1)
            wx += GRID_STEP

        wy = wy_min
        while wy <= wy_max:
            pts = []
            wx = wx_min
            while wx <= wx_max:
                pts.append(_to_px(wx, wy))
                wx += 0.5
            for i in range(1, len(pts)):
                if (0 <= pts[i - 1][0] < w * self._scale and 0 <= pts[i - 1][1] < h * self._scale
                        and 0 <= pts[i][0] < w * self._scale and 0 <= pts[i][1] < h * self._scale):
                    cv2.line(self.overlay, pts[i - 1], pts[i], color, 1)
            wy += GRID_STEP

    def _save_yaml(self) -> None:
        lines: list[str] = [
            "court:",
            "  enabled: true",
            "  pixel_points:",
        ]
        for px, py in self.pixel_points:
            lines.append(f"    - [{px}, {py}]")
        lines.append("  world_points:")
        for wx, wy in self.world_points:
            lines.append(f"    - [{wx}, {wy}]")
        yaml_text = "\n".join(lines) + "\n"

        print("\n" + "=" * 50)
        print("YAML snippet (copy into your experiment config):")
        print("=" * 50)
        print(yaml_text)
        print("=" * 50)

        if self.output_path:
            self.output_path.write_text(yaml_text, encoding="utf-8")
            print(f"Saved to {self.output_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Interactive court calibration tool")
    parser.add_argument("--video", required=True, help="Path to input video file")
    parser.add_argument("--output", default=None, help="Output YAML file path")
    args = parser.parse_args()

    video_path = Path(args.video).expanduser().resolve()
    if not video_path.exists():
        print(f"ERROR: video not found: {video_path}")
        return 1

    output_path = Path(args.output) if args.output else None
    session = CalibrationSession(video_path, output_path)
    return session.run()


if __name__ == "__main__":
    raise SystemExit(main())
