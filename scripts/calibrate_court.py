#!/usr/bin/env python3
"""交互式球场标定工具。

在视频帧中点击已知球场线交点，然后在右侧球场俯视示意图中点击对应交点，
生成可放入实验配置的 YAML 标定片段。

用法：
    python scripts/calibrate_court.py --video data/videos/match.mp4 [--output court.yaml]
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover - Pillow is optional.
    Image = None
    ImageDraw = None
    ImageFont = None

GRID_STEP = 2.0
MAX_DISPLAY_WIDTH = 1400
MAX_DISPLAY_HEIGHT = 900
COURT_PANEL_WIDTH = 520
MARKER_RADIUS = 6
COURT_POINT_RADIUS = 7
COURT_HIT_RADIUS = 20
FONT = cv2.FONT_HERSHEY_SIMPLEX
FONT_SCALE = 0.5
DEFAULT_VIDEO_PATH = "data/samples/record/VID_20260504_100653.mp4"
DEFAULT_FPS = 60.0
DEFAULT_RENDER_WIDTH = 1920
DEFAULT_RENDER_HEIGHT = 1080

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


@dataclass(frozen=True)
class ReferencePoint:
    name: str
    x: float
    y: float


REFERENCE_POINTS = [
    ReferencePoint("近侧发球线 x 中线", CENTER_X, NEAR_SERVICE_Y),
    ReferencePoint("远侧发球线 x 中线", CENTER_X, FAR_SERVICE_Y),
    ReferencePoint("近侧发球线 x 单打左边线", SINGLES_LEFT_X, NEAR_SERVICE_Y),
    ReferencePoint("近侧发球线 x 单打右边线", SINGLES_RIGHT_X, NEAR_SERVICE_Y),
    ReferencePoint("远侧发球线 x 单打左边线", SINGLES_LEFT_X, FAR_SERVICE_Y),
    ReferencePoint("远侧发球线 x 单打右边线", SINGLES_RIGHT_X, FAR_SERVICE_Y),
    ReferencePoint("近侧底线 x 双打左边线", 0.0, 0.0),
    ReferencePoint("近侧底线 x 单打左边线", SINGLES_LEFT_X, 0.0),
    ReferencePoint("近侧底线 x 单打右边线", SINGLES_RIGHT_X, 0.0),
    ReferencePoint("近侧底线 x 双打右边线", COURT_WIDTH_DOUBLES, 0.0),
    ReferencePoint("远侧底线 x 双打左边线", 0.0, COURT_LENGTH),
    ReferencePoint("远侧底线 x 单打左边线", SINGLES_LEFT_X, COURT_LENGTH),
    ReferencePoint("远侧底线 x 单打右边线", SINGLES_RIGHT_X, COURT_LENGTH),
    ReferencePoint("远侧底线 x 双打右边线", COURT_WIDTH_DOUBLES, COURT_LENGTH),
    ReferencePoint("网线地面投影 x 双打左边线", 0.0, NET_Y),
    ReferencePoint("网线地面投影 x 单打左边线", SINGLES_LEFT_X, NET_Y),
    ReferencePoint("网线地面投影 x 中线", CENTER_X, NET_Y),
    ReferencePoint("网线地面投影 x 单打右边线", SINGLES_RIGHT_X, NET_Y),
    ReferencePoint("网线地面投影 x 双打右边线", COURT_WIDTH_DOUBLES, NET_Y),
]

PIL_FONT_PATHS = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]

_FONT_CACHE: dict[int, object] = {}


def _pil_font(size: int) -> object | None:
    if ImageFont is None:
        return None
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    for font_path in PIL_FONT_PATHS:
        if Path(font_path).exists():
            font = ImageFont.truetype(font_path, size)
            _FONT_CACHE[size] = font
            return font
    return None


def _ascii_fallback(text: str) -> str:
    fallback = text.encode("ascii", "ignore").decode("ascii").strip()
    return fallback if fallback else "..."


def _draw_text(
    image: np.ndarray,
    text: str,
    position: tuple[int, int],
    color: tuple[int, int, int],
    size: int = 16,
    thickness: int = 1,
    fallback_text: str | None = None,
) -> None:
    font = _pil_font(size)
    if Image is not None and ImageDraw is not None and font is not None:
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        pil_image = Image.fromarray(rgb)
        draw = ImageDraw.Draw(pil_image)
        draw.text(
            position,
            text,
            font=font,
            fill=(color[2], color[1], color[0]),
        )
        image[:] = cv2.cvtColor(np.array(pil_image), cv2.COLOR_RGB2BGR)
        return

    cv2.putText(
        image,
        _ascii_fallback(fallback_text or text),
        position,
        FONT,
        max(size / 32.0, 0.35),
        color,
        thickness,
        cv2.LINE_AA,
    )


class CalibrationSession:
    def __init__(
        self,
        video_path: Path,
        output_path: Path | None = None,
        experiment_output_path: Path | None = None,
        experiment_video_path: str = DEFAULT_VIDEO_PATH,
        experiment_fps: float = DEFAULT_FPS,
    ) -> None:
        self.video_path = video_path
        self.output_path = output_path
        self.experiment_output_path = experiment_output_path
        self.experiment_video_path = experiment_video_path
        self.experiment_fps = experiment_fps
        self.pixel_points: list[tuple[int, int]] = []
        self.world_points: list[tuple[float, float]] = []
        self.base_frame: np.ndarray | None = None
        self.overlay: np.ndarray | None = None
        self.homography: np.ndarray | None = None
        self.pending_pixel: tuple[int, int] | None = None
        self.hover_reference_index: int | None = None
        self.court_rect: tuple[int, int, int, int] | None = None
        self.status_text = "先在左侧视频点击白线交点，再在右侧俯视球场点对应交点。"
        self.window_name = "Court Calibration | u undo | r reset | s save | q quit"
        self._scale = 1.0

    def run(self) -> int:
        cap = cv2.VideoCapture(str(self.video_path))
        if not cap.isOpened():
            print(f"错误：无法打开视频 {self.video_path}")
            return 1

        ret, frame = cap.read()
        cap.release()
        if not ret:
            print("错误：无法读取视频第一帧")
            return 1

        h, w = frame.shape[:2]
        self._scale = min(MAX_DISPLAY_WIDTH / w, MAX_DISPLAY_HEIGHT / h, 1.0)
        if self._scale < 1.0:
            frame = cv2.resize(frame, (int(w * self._scale), int(h * self._scale)))

        self.base_frame = frame.copy()
        self._redraw()

        cv2.namedWindow(self.window_name, cv2.WINDOW_NORMAL)
        cv2.setMouseCallback(self.window_name, self._on_click)

        self._print_instructions()

        while True:
            cv2.imshow(self.window_name, self.overlay)
            key = cv2.waitKey(20) & 0xFF
            if key == ord("q"):
                break
            if key == ord("u"):
                if self.pending_pixel is not None:
                    self.pending_pixel = None
                    self.status_text = "已取消待匹配的视频点。"
                    print(self.status_text)
                    self._redraw()
                elif self.pixel_points:
                    self.pixel_points.pop()
                    self.world_points.pop()
                    self.status_text = f"已撤销最后一个点，当前剩余 {len(self.pixel_points)} 个点。"
                    print(self.status_text)
                    self._recompute()
                    self._redraw()
            if key == ord("r"):
                self.pixel_points.clear()
                self.world_points.clear()
                self.homography = None
                self.pending_pixel = None
                self.status_text = "已重置全部标定点。"
                print(self.status_text)
                self._redraw()
            if key == ord("s"):
                if len(self.pixel_points) >= 4:
                    self._save_yaml()
                else:
                    self.status_text = f"至少需要 4 个点才能保存，当前只有 {len(self.pixel_points)} 个。"
                    print(self.status_text)
                    self._redraw()

        cv2.destroyAllWindows()
        return 0

    def _on_click(self, event: int, x: int, y: int, _flags: int, _param: object) -> None:
        if event == cv2.EVENT_MOUSEMOVE:
            hover_index = self._reference_index_at(x, y)
            if hover_index != self.hover_reference_index:
                self.hover_reference_index = hover_index
                self._redraw()
            return

        if event == cv2.EVENT_RBUTTONDOWN and self.pending_pixel is not None:
            self.pending_pixel = None
            self.status_text = "已取消待匹配的视频点。"
            print(self.status_text)
            self._redraw()
            return

        if event != cv2.EVENT_LBUTTONDOWN:
            return

        assert self.base_frame is not None
        image_h, image_w = self.base_frame.shape[:2]
        if 0 <= x < image_w and 0 <= y < image_h:
            px = int(x / self._scale)
            py = int(y / self._scale)
            self.pending_pixel = (px, py)
            self.status_text = (
                f"已选视频点 ({px}, {py})，请在右侧球场俯视图点击对应交点。"
            )
            print(self.status_text)
            self._redraw()
            return

        selected_index = self._reference_index_at(x, y)
        if selected_index is None:
            self.status_text = "请点击左侧视频区域，或点击右侧球场示意图中的圆点。"
            print(self.status_text)
            self._redraw()
            return
        if self.pending_pixel is None:
            self.status_text = "请先在左侧视频中点击一个白线交点，再选择右侧球场点。"
            print(self.status_text)
            self._redraw()
            return

        selected = REFERENCE_POINTS[selected_index]
        px, py = self.pending_pixel
        self.pixel_points.append((px, py))
        self.world_points.append((selected.x, selected.y))
        self.pending_pixel = None
        print(
            f"已添加第 {len(self.pixel_points)} 个点：像素=({px}, {py})，"
            f"球场坐标=({selected.x:.3f}, {selected.y:.3f})，{selected.name}"
        )
        self.status_text = f"已添加：{selected.name}。当前 {len(self.pixel_points)} 个点。"

        self._recompute()
        self._redraw()

    def _print_instructions(self) -> None:
        print("\n=== 球场手动标定工具 ===")
        print("操作流程：")
        print("  1. 在视频画面中点击一个已知的地面白线交点")
        print("  2. 在右侧球场俯视示意图中点击对应的交点圆点")
        print("  3. 至少添加 4 个点，建议 6-10 个，点位越分散越好")
        print("  4. 添加 4 个点后会显示绿色网格，用它检查是否贴合球场线")
        print("快捷键：u=撤销或取消待选点  r=重置  s=保存 YAML  q=退出")
        print("鼠标右键：取消当前待匹配的视频点\n")
        print("坐标系：双打场，单位米")
        print("  x=0 左侧双打边线，x=10.97 右侧双打边线")
        print("  y=0 近侧底线，y=23.77 远侧底线，网线地面投影 y=11.885\n")
        print("右侧俯视图可选点位：")
        for idx, point in enumerate(REFERENCE_POINTS, start=1):
            print(f"  {idx:2d}. {point.name} -> [{point.x:.3f}, {point.y:.3f}]")
        print()

    def _recompute(self) -> None:
        if len(self.pixel_points) < 4:
            self.homography = None
            return
        src = np.array([list(p) for p in self.pixel_points], dtype=np.float32)
        dst = np.array([list(p) for p in self.world_points], dtype=np.float32)
        H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)
        if H is not None and mask is not None:
            inlier_count = int(mask.sum())
            print(f"单应性矩阵已计算：内点 {inlier_count}/{len(src)}。")
        self.homography = H

    def _redraw(self) -> None:
        assert self.base_frame is not None
        image_h, image_w = self.base_frame.shape[:2]
        self.overlay = np.full(
            (image_h, image_w + COURT_PANEL_WIDTH, 3),
            (246, 247, 249),
            dtype=np.uint8,
        )
        self.overlay[:, :image_w] = self.base_frame.copy()

        for i, (px, py) in enumerate(self.pixel_points):
            sx = int(px * self._scale)
            sy = int(py * self._scale)
            cv2.circle(self.overlay, (sx, sy), MARKER_RADIUS, (0, 0, 255), -1)
            cv2.putText(
                self.overlay, str(i + 1), (sx + 10, sy - 6),
                FONT, FONT_SCALE, (0, 0, 255), 2,
            )

        if self.pending_pixel is not None:
            sx = int(self.pending_pixel[0] * self._scale)
            sy = int(self.pending_pixel[1] * self._scale)
            cv2.circle(self.overlay, (sx, sy), MARKER_RADIUS + 4, (0, 220, 255), 2)
            cv2.drawMarker(
                self.overlay,
                (sx, sy),
                (0, 220, 255),
                markerType=cv2.MARKER_CROSS,
                markerSize=18,
                thickness=2,
            )

        if self.homography is not None:
            self._draw_grid()

        self._draw_court_panel()

    def _world_to_panel_px(self, wx: float, wy: float) -> tuple[int, int]:
        assert self.court_rect is not None
        left, top, width, height = self.court_rect
        sx = left + int(round(wx / COURT_WIDTH_DOUBLES * width))
        sy = top + height - int(round(wy / COURT_LENGTH * height))
        return sx, sy

    def _reference_index_at(self, x: int, y: int) -> int | None:
        if self.court_rect is None:
            return None
        best_index: int | None = None
        best_dist = float(COURT_HIT_RADIUS)
        for idx, point in enumerate(REFERENCE_POINTS):
            px, py = self._world_to_panel_px(point.x, point.y)
            dist = float(np.hypot(x - px, y - py))
            if dist <= best_dist:
                best_index = idx
                best_dist = dist
        return best_index

    def _draw_court_panel(self) -> None:
        assert self.base_frame is not None
        assert self.overlay is not None
        image_h, image_w = self.base_frame.shape[:2]
        panel_x = image_w

        cv2.rectangle(
            self.overlay,
            (panel_x, 0),
            (panel_x + COURT_PANEL_WIDTH - 1, image_h - 1),
            (246, 247, 249),
            -1,
        )
        cv2.line(self.overlay, (panel_x, 0), (panel_x, image_h), (210, 215, 222), 1)

        _draw_text(
            self.overlay,
            "球场俯视点选",
            (panel_x + 18, 16),
            (30, 41, 59),
            22,
            fallback_text="Court point picker",
        )
        _draw_text(
            self.overlay,
            "左侧点视频交点，右侧点对应圆点",
            (panel_x + 18, 48),
            (71, 85, 105),
            15,
            fallback_text="Click video point, then matching court dot",
        )
        status_fallback = (
            "Pending video point: click a court dot"
            if self.pending_pixel is not None
            else f"Points: {len(self.pixel_points)} | u undo | r reset | s save | q quit"
        )
        _draw_text(
            self.overlay,
            self.status_text,
            (panel_x + 18, image_h - 34),
            (15, 118, 110) if self.pending_pixel else (71, 85, 105),
            14,
            fallback_text=status_fallback,
        )

        available_width = COURT_PANEL_WIDTH - 96
        available_height = max(image_h - 170, 360)
        court_scale = min(
            available_width / COURT_WIDTH_DOUBLES,
            available_height / COURT_LENGTH,
        )
        court_w = int(round(COURT_WIDTH_DOUBLES * court_scale))
        court_h = int(round(COURT_LENGTH * court_scale))
        court_left = panel_x + (COURT_PANEL_WIDTH - court_w) // 2
        court_top = max(88, (image_h - court_h) // 2)
        if court_top + court_h > image_h - 60:
            court_top = max(82, image_h - court_h - 60)
        self.court_rect = (court_left, court_top, court_w, court_h)

        self._draw_court_lines()
        self._draw_reference_points()

    def _draw_court_lines(self) -> None:
        assert self.overlay is not None
        line_color = (235, 235, 235)
        fill_color = (57, 135, 93)
        net_color = (40, 45, 52)

        assert self.court_rect is not None
        left, top, width, height = self.court_rect
        cv2.rectangle(self.overlay, (left - 10, top - 10), (left + width + 10, top + height + 10), (42, 111, 76), -1)
        cv2.rectangle(self.overlay, (left, top), (left + width, top + height), fill_color, -1)

        def p(wx: float, wy: float) -> tuple[int, int]:
            return self._world_to_panel_px(wx, wy)

        def draw_line(a: tuple[float, float], b: tuple[float, float], color: tuple[int, int, int] = line_color, thickness: int = 2) -> None:
            cv2.line(self.overlay, p(*a), p(*b), color, thickness, cv2.LINE_AA)

        draw_line((0.0, 0.0), (COURT_WIDTH_DOUBLES, 0.0), thickness=3)
        draw_line((0.0, COURT_LENGTH), (COURT_WIDTH_DOUBLES, COURT_LENGTH), thickness=3)
        draw_line((0.0, 0.0), (0.0, COURT_LENGTH), thickness=3)
        draw_line((COURT_WIDTH_DOUBLES, 0.0), (COURT_WIDTH_DOUBLES, COURT_LENGTH), thickness=3)
        draw_line((SINGLES_LEFT_X, 0.0), (SINGLES_LEFT_X, COURT_LENGTH))
        draw_line((SINGLES_RIGHT_X, 0.0), (SINGLES_RIGHT_X, COURT_LENGTH))
        draw_line((SINGLES_LEFT_X, NEAR_SERVICE_Y), (SINGLES_RIGHT_X, NEAR_SERVICE_Y))
        draw_line((SINGLES_LEFT_X, FAR_SERVICE_Y), (SINGLES_RIGHT_X, FAR_SERVICE_Y))
        draw_line((CENTER_X, NEAR_SERVICE_Y), (CENTER_X, FAR_SERVICE_Y))
        draw_line((0.0, NET_Y), (COURT_WIDTH_DOUBLES, NET_Y), color=net_color, thickness=3)

        _draw_text(
            self.overlay,
            "远侧底线 y=23.77",
            (left + 4, top - 28),
            (71, 85, 105),
            13,
            fallback_text="far baseline y=23.77",
        )
        _draw_text(
            self.overlay,
            "近侧底线 y=0",
            (left + 4, top + height + 16),
            (71, 85, 105),
            13,
            fallback_text="near baseline y=0",
        )

    def _draw_reference_points(self) -> None:
        assert self.overlay is not None
        used_world_points = set(self.world_points)
        active_color = (20, 184, 166) if self.pending_pixel is not None else (148, 163, 184)

        for idx, point in enumerate(REFERENCE_POINTS):
            sx, sy = self._world_to_panel_px(point.x, point.y)
            is_used = (point.x, point.y) in used_world_points
            is_hover = idx == self.hover_reference_index
            fill = (37, 99, 235) if is_used else active_color
            if is_hover:
                cv2.circle(self.overlay, (sx, sy), COURT_POINT_RADIUS + 7, (0, 220, 255), 2, cv2.LINE_AA)
            cv2.circle(self.overlay, (sx, sy), COURT_POINT_RADIUS, fill, -1, cv2.LINE_AA)
            cv2.circle(self.overlay, (sx, sy), COURT_POINT_RADIUS, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(
                self.overlay,
                str(idx + 1),
                (sx + 9, sy + 4),
                FONT,
                0.36,
                (15, 23, 42),
                1,
                cv2.LINE_AA,
            )

        if self.hover_reference_index is not None:
            point = REFERENCE_POINTS[self.hover_reference_index]
            assert self.court_rect is not None
            left, top, _width, height = self.court_rect
            text_y = min(top + height + 38, self.overlay.shape[0] - 62)
            _draw_text(
                self.overlay,
                f"{self.hover_reference_index + 1}. {point.name}",
                (left, text_y),
                (15, 23, 42),
                14,
                fallback_text=f"{self.hover_reference_index + 1}. selected reference point",
            )
            _draw_text(
                self.overlay,
                f"[{point.x:.3f}, {point.y:.3f}] m",
                (left, text_y + 22),
                (71, 85, 105),
                13,
            )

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
                if (0 <= pts[i - 1][0] < w and 0 <= pts[i - 1][1] < h
                        and 0 <= pts[i][0] < w and 0 <= pts[i][1] < h):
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
                if (0 <= pts[i - 1][0] < w and 0 <= pts[i - 1][1] < h
                        and 0 <= pts[i][0] < w and 0 <= pts[i][1] < h):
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
        print("YAML 标定片段：")
        print("=" * 50)
        print(yaml_text)
        print("=" * 50)

        if self.output_path:
            self.output_path.write_text(yaml_text, encoding="utf-8")
            print(f"已保存标定片段到 {self.output_path}")
        if self.experiment_output_path:
            experiment_text = self._build_experiment_yaml()
            self.experiment_output_path.write_text(experiment_text, encoding="utf-8")
            print(f"已保存完整实验配置到 {self.experiment_output_path}")

    def _build_experiment_yaml(self) -> str:
        lines: list[str] = [
            "experiment_name: record_video_court",
            "input:",
            "  mode: video_file",
            f"  path: {self.experiment_video_path}",
            f"  fps: {self.experiment_fps}",
            "output:",
            "  root_dir: logs/runs",
            "pipeline:",
            "  detector:",
            "    type: hsv_threshold",
            "    confidence_threshold: 0.04",
            "    min_area_px: 2",
            "    max_area_px: 80",
            "    ball_rgb_threshold:",
            "      red_min: 150",
            "      green_min: 180",
            "      blue_max: 185",
            "    ball_hsv_threshold:",
            "      hue_min: 25",
            "      hue_max: 45",
            "      saturation_min: 70",
            "      value_min: 150",
            "    roi:",
            "      x_min: 1300",
            "      y_min: 180",
            "      x_max: 1920",
            "      y_max: 900",
            "  tracker:",
            "    max_match_distance_px: 120",
            "  estimator:",
            "    type: kalman",
            "    process_noise: 1.0",
            "    measurement_noise: 2.0",
            "  predictor:",
            "    type: linear",
            "    horizon_frames: 6",
            "render:",
            f"  width: {DEFAULT_RENDER_WIDTH}",
            f"  height: {DEFAULT_RENDER_HEIGHT}",
            "  save_debug_frames: false",
            "  save_debug_video: true",
            "court:",
            "  enabled: true",
            "  pixel_points:",
        ]
        for px, py in self.pixel_points:
            lines.append(f"    - [{px}, {py}]")
        lines.append("  world_points:")
        for wx, wy in self.world_points:
            lines.append(f"    - [{wx}, {wy}]")
        return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="交互式球场标定工具",
        usage="python3 scripts/calibrate_court.py --video 视频路径 [--output 标定片段路径]",
        add_help=False,
    )
    parser._optionals.title = "选项"
    parser.add_argument("-h", "--help", action="help", help="显示帮助信息并退出")
    parser.add_argument("--video", required=True, help="输入视频文件路径")
    parser.add_argument("--output", default=None, help="标定 YAML 片段输出路径")
    parser.add_argument(
        "--experiment-output",
        default=None,
        help="可选：保存完整实验配置的路径。",
    )
    parser.add_argument(
        "--experiment-video-path",
        default=DEFAULT_VIDEO_PATH,
        help="写入完整实验配置的视频路径，默认使用相对仓库根目录的记录视频路径。",
    )
    parser.add_argument(
        "--experiment-fps",
        type=float,
        default=DEFAULT_FPS,
        help="写入完整实验配置的 FPS。",
    )
    args = parser.parse_args()

    video_path = Path(args.video).expanduser().resolve()
    if not video_path.exists():
        print(f"错误：视频不存在：{video_path}")
        return 1

    output_path = Path(args.output) if args.output else None
    experiment_output_path = Path(args.experiment_output) if args.experiment_output else None
    session = CalibrationSession(
        video_path,
        output_path,
        experiment_output_path,
        args.experiment_video_path,
        args.experiment_fps,
    )
    return session.run()


if __name__ == "__main__":
    raise SystemExit(main())
