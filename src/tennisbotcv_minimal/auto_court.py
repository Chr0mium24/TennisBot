"""Automatic court line detection and homography recovery.

Detects court lines via Canny+HoughLinesP, clusters into families
(constant-x / constant-y world orientation), enumerates family labelings,
recovers homography from intersection points, and scores candidates via
Distance Transform overlap with edge image.

Key design:
- Segments extended to infinite parametric lines for intersection computation
- Only 2 orderings per family (ascending/descending spatial) instead of N!
- Cross-product sign constraint filters impossible H candidates
- DT(255-edges) scoring: lower = projected lines closer to real edges
- Both edge sources (gray, green mask) tried; best balanced families selected
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import cv2
import numpy as np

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

CONSTANT_Y_VALUES = [0.0, NEAR_SERVICE_Y, NET_Y, FAR_SERVICE_Y, COURT_LENGTH]
CONSTANT_X_VALUES = [0.0, SINGLES_LEFT_X, CENTER_X, SINGLES_RIGHT_X, COURT_WIDTH_DOUBLES]

COURT_LINES_WORLD = [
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

CANNY_LOW = 50
CANNY_HIGH = 150
HOUGH_THRESHOLD = 60
HOUGH_MIN_LENGTH = 30
HOUGH_MAX_GAP = 10
MIN_LINE_LENGTH = 25
MAX_LINES_PER_FAMILY = 5
MERGE_DIST = 20.0
MERGE_ANGLE = 0.15


@dataclass
class LineSegment:
    start: tuple[float, float]
    end: tuple[float, float]
    angle_rad: float = 0.0
    length: float = 0.0
    mid_x: float = 0.0
    mid_y: float = 0.0

    def __post_init__(self):
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        self.length = math.hypot(dx, dy)
        self.angle_rad = math.atan2(dy, dx) % math.pi
        self.mid_x = (self.start[0] + self.end[0]) / 2
        self.mid_y = (self.start[1] + self.end[1]) / 2

    def normalized_angle(self) -> float:
        a = self.angle_rad % math.pi
        if a > math.pi / 2:
            a = math.pi - a
        return a

    def direction(self) -> tuple[float, float]:
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        norm = math.hypot(dx, dy)
        if norm < 1e-9:
            return (1.0, 0.0)
        return (dx / norm, dy / norm)


@dataclass
class LineFamily:
    segments: list[LineSegment] = field(default_factory=list)


@dataclass
class DetectionResult:
    H: np.ndarray
    H_inv: np.ndarray
    family_y: LineFamily
    family_x: LineFamily
    score: float


def _infinite_line_intersection(
    s1: LineSegment, s2: LineSegment
) -> tuple[float, float] | None:
    dx1, dy1 = s1.direction()
    dx2, dy2 = s2.direction()
    det = dx1 * dy2 - dy1 * dx2
    if abs(det) < 1e-9:
        return None
    t = ((s2.start[0] - s1.start[0]) * dy2 - (s2.start[1] - s1.start[1]) * dx2) / det
    ix = s1.start[0] + t * dx1
    iy = s1.start[1] + t * dy1
    return (ix, iy)


class AutoCourtDetector:
    def __init__(
        self,
        canny_low: int = CANNY_LOW,
        canny_high: int = CANNY_HIGH,
        hough_threshold: int = HOUGH_THRESHOLD,
        hough_min_length: int = HOUGH_MIN_LENGTH,
        hough_max_gap: int = HOUGH_MAX_GAP,
        min_line_length: float = MIN_LINE_LENGTH,
        max_lines_per_family: int = MAX_LINES_PER_FAMILY,
    ):
        self.canny_low = canny_low
        self.canny_high = canny_high
        self.hough_threshold = hough_threshold
        self.hough_min_length = hough_min_length
        self.hough_max_gap = hough_max_gap
        self.min_line_length = min_line_length
        self.max_lines_per_family = max_lines_per_family
        self._last_result: DetectionResult | None = None

    def detect(self, frame: np.ndarray) -> DetectionResult | None:
        h, w = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame

        result = self._compute_edges_and_segments(frame, gray)
        if result is None:
            return None
        edges, segments = result

        families = self._cluster_by_angle(segments)
        if families is None:
            return None

        dt = cv2.distanceTransform(cv2.bitwise_not(edges), cv2.DIST_L2, 5)

        best_result: DetectionResult | None = None
        best_score = float("inf")

        for family_y_idx, family_x_idx in [(0, 1), (1, 0)]:
            fam_y_raw = families[family_y_idx]
            fam_x_raw = families[family_x_idx]
            if len(fam_y_raw.segments) < 1 or len(fam_x_raw.segments) < 1:
                continue

            n_y = min(len(fam_y_raw.segments), self.max_lines_per_family, len(CONSTANT_Y_VALUES))
            n_x = min(len(fam_x_raw.segments), self.max_lines_per_family, len(CONSTANT_X_VALUES))

            fam_y = LineFamily(segments=sorted(fam_y_raw.segments[:n_y], key=lambda s: s.mid_y))
            fam_x = LineFamily(segments=sorted(fam_x_raw.segments[:n_x], key=lambda s: s.mid_x))

            y_combos = list(itertools.combinations(CONSTANT_Y_VALUES, n_y))
            x_combos = list(itertools.combinations(CONSTANT_X_VALUES, n_x))

            for y_labels in y_combos:
                for x_labels in x_combos:
                    for y_flip in (False, True):
                        y_sorted = list(reversed(y_labels)) if y_flip else list(y_labels)
                        for x_flip in (False, True):
                            x_sorted = list(reversed(x_labels)) if x_flip else list(x_labels)

                            H = self._compute_homography(
                                fam_y, fam_x, y_sorted, x_sorted, h, w
                            )
                            if H is None:
                                continue

                            score = self._score_homography(H, dt, w, h)
                            if score < best_score:
                                best_score = score
                                H_inv = np.linalg.inv(H)
                                best_result = DetectionResult(
                                    H=H, H_inv=H_inv,
                                    family_y=fam_y, family_x=fam_x,
                                    score=score,
                                )

        if best_result is not None:
            self._last_result = best_result
        return best_result

    def draw_virtual_court(
        self,
        frame: np.ndarray,
        H_inv: np.ndarray | None = None,
        color: tuple[int, int, int] = (0, 255, 0),
        thickness: int = 2,
    ) -> np.ndarray:
        if H_inv is None:
            if self._last_result is not None:
                H_inv = self._last_result.H_inv
            else:
                return frame

        vis = frame.copy()
        fh, fw = vis.shape[:2]
        for name, p1, p2 in COURT_LINES_WORLD:
            n_pts = 50
            world_pts = np.zeros((n_pts, 1, 2), dtype=np.float32)
            for k in range(n_pts):
                t = k / max(n_pts - 1, 1)
                world_pts[k, 0, 0] = p1[0] + (p2[0] - p1[0]) * t
                world_pts[k, 0, 1] = p1[1] + (p2[1] - p1[1]) * t
            pixel_pts = cv2.perspectiveTransform(world_pts, H_inv)

            for k in range(n_pts - 1):
                x1 = int(round(pixel_pts[k, 0, 0]))
                y1 = int(round(pixel_pts[k, 0, 1]))
                x2 = int(round(pixel_pts[k + 1, 0, 0]))
                y2 = int(round(pixel_pts[k + 1, 0, 1]))
                if (0 <= x1 < fw and 0 <= y1 < fh) or (0 <= x2 < fw and 0 <= y2 < fh):
                    cv2.line(vis, (x1, y1), (x2, y2), color, thickness)
        return vis

    def _compute_edges_and_segments(
        self, frame: np.ndarray, gray: np.ndarray
    ) -> tuple[np.ndarray, list[LineSegment]] | None:
        candidates: list[tuple[np.ndarray, list[LineSegment]]] = []

        edges_gray = cv2.Canny(gray, self.canny_low, self.canny_high)
        if cv2.countNonZero(edges_gray) >= 50:
            segs_gray = self._detect_segments(edges_gray)
            if len(segs_gray) >= 3:
                candidates.append((edges_gray, segs_gray))

        if frame.ndim == 3:
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            mask = cv2.inRange(hsv, np.array([35, 40, 40]), np.array([85, 255, 255]))
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
            edges_mask = cv2.Canny(mask, self.canny_low, self.canny_high)
            if cv2.countNonZero(edges_mask) >= 50:
                segs_mask = self._detect_segments(edges_mask)
                if len(segs_mask) >= 3:
                    candidates.append((edges_mask, segs_mask))

        if not candidates:
            return None

        best = None
        best_min_family = 0
        for edges, segs in candidates:
            fams = self._cluster_by_angle(segs)
            if fams is None:
                continue
            min_fam = min(len(fams[0].segments), len(fams[1].segments))
            if min_fam > best_min_family:
                best_min_family = min_fam
                best = (edges, segs)

        if best is not None:
            return best

        return (edges_gray, self._detect_segments(edges_gray)) if cv2.countNonZero(edges_gray) >= 50 else None

    def _detect_segments(self, edges: np.ndarray) -> list[LineSegment]:
        lines = cv2.HoughLinesP(
            edges, 1, np.pi / 180, self.hough_threshold,
            minLineLength=self.hough_min_length, maxLineGap=self.hough_max_gap,
        )
        if lines is None:
            return []

        segments: list[LineSegment] = []
        for x1, y1, x2, y2 in lines[:, 0]:
            seg = LineSegment(start=(float(x1), float(y1)), end=(float(x2), float(y2)))
            if seg.length >= self.min_line_length:
                segments.append(seg)

        return self._merge_nearby(segments)

    def _merge_nearby(self, segments: list[LineSegment]) -> list[LineSegment]:
        if len(segments) <= 1:
            return segments

        segments_by_length = sorted(segments, key=lambda s: -s.length)
        used = [False] * len(segments_by_length)
        merged: list[LineSegment] = []

        for i, seg_i in enumerate(segments_by_length):
            if used[i]:
                continue
            group = [seg_i]
            used[i] = True
            for j in range(i + 1, len(segments_by_length)):
                if used[j]:
                    continue
                seg_j = segments_by_length[j]

                a_diff = abs(seg_i.angle_rad - seg_j.angle_rad)
                a_diff = min(a_diff, math.pi - a_diff)
                if a_diff > MERGE_ANGLE:
                    continue

                min_d = min(
                    math.hypot(seg_i.start[0] - seg_j.start[0], seg_i.start[1] - seg_j.start[1]),
                    math.hypot(seg_i.start[0] - seg_j.end[0], seg_i.start[1] - seg_j.end[1]),
                    math.hypot(seg_i.end[0] - seg_j.start[0], seg_i.end[1] - seg_j.start[1]),
                    math.hypot(seg_i.end[0] - seg_j.end[0], seg_i.end[1] - seg_j.end[1]),
                )
                if min_d < MERGE_DIST:
                    group.append(seg_j)
                    used[j] = True

            dx = sum(math.cos(s.angle_rad) for s in group) / len(group)
            dy = sum(math.sin(s.angle_rad) for s in group) / len(group)
            norm = math.hypot(dx, dy)
            if norm < 1e-9:
                merged.append(seg_i)
                continue
            dx /= norm
            dy /= norm

            projections = []
            for s in group:
                for p in (s.start, s.end):
                    t = (p[0] - group[0].start[0]) * dx + (p[1] - group[0].start[1]) * dy
                    projections.append((t, p))
            projections.sort(key=lambda x: x[0])

            new_start = projections[0][1]
            new_end = projections[-1][1]
            if math.hypot(new_end[0] - new_start[0], new_end[1] - new_start[1]) < self.min_line_length:
                merged.append(seg_i)
                continue

            merged.append(LineSegment(start=new_start, end=new_end))

        return merged

    def _cluster_by_angle(self, segments: list[LineSegment]) -> list[LineFamily] | None:
        if len(segments) < 2:
            return None

        best = self._kmeans_2clusters(segments)
        if best is not None:
            return best

        return self._gap_cluster(segments)

    def _kmeans_2clusters(self, segments: list[LineSegment]) -> list[LineFamily] | None:
        angles = [s.normalized_angle() for s in segments]
        if len(angles) < 2:
            return None

        sorted_a = sorted(angles)
        n = len(sorted_a)
        center_a = sorted_a[n // 4]
        center_b = sorted_a[3 * n // 4]

        for _ in range(30):
            group_a_indices = [i for i, a in enumerate(angles) if abs(a - center_a) < abs(a - center_b)]
            group_b_indices = [i for i, a in enumerate(angles) if abs(a - center_a) >= abs(a - center_b)]
            if not group_a_indices or not group_b_indices:
                return None
            new_a = sum(angles[i] for i in group_a_indices) / len(group_a_indices)
            new_b = sum(angles[i] for i in group_b_indices) / len(group_b_indices)
            if abs(new_a - center_a) < 1e-6 and abs(new_b - center_b) < 1e-6:
                break
            center_a = new_a
            center_b = new_b

        if abs(center_a - center_b) < math.radians(3):
            return None

        group_a = [segments[i] for i in group_a_indices]
        group_b = [segments[i] for i in group_b_indices]

        group_a.sort(key=lambda s: -s.length)
        group_b.sort(key=lambda s: -s.length)

        if len(group_a) < 1 or len(group_b) < 1:
            return None

        return [
            LineFamily(segments=group_a[:self.max_lines_per_family]),
            LineFamily(segments=group_b[:self.max_lines_per_family]),
        ]

    def _gap_cluster(self, segments: list[LineSegment]) -> list[LineFamily] | None:
        indexed = [(s.normalized_angle(), s) for s in segments]
        indexed.sort(key=lambda x: x[0])

        best_gap = 0
        best_split = -1
        for i in range(len(indexed) - 1):
            gap = indexed[i + 1][0] - indexed[i][0]
            if gap > best_gap:
                best_gap = gap
                best_split = i

        if best_gap < math.radians(5):
            return None

        group_a = [indexed[i][1] for i in range(best_split + 1)]
        group_b = [indexed[i][1] for i in range(best_split + 1, len(indexed))]

        if len(group_a) < 1 or len(group_b) < 1:
            return None

        group_a.sort(key=lambda s: -s.length)
        group_b.sort(key=lambda s: -s.length)

        return [
            LineFamily(segments=group_a[:self.max_lines_per_family]),
            LineFamily(segments=group_b[:self.max_lines_per_family]),
        ]

    def _compute_homography(
        self,
        fam_y: LineFamily,
        fam_x: LineFamily,
        y_labels: list[float],
        x_labels: list[float],
        h: int,
        w: int,
    ) -> np.ndarray | None:
        margin = max(w, h) * 2

        pixel_pts: list[tuple[float, float]] = []
        world_pts: list[tuple[float, float]] = []

        for i, seg_y in enumerate(fam_y.segments):
            for j, seg_x in enumerate(fam_x.segments):
                pt = _infinite_line_intersection(seg_y, seg_x)
                if pt is None:
                    continue
                px, py = pt
                if not (-margin <= px <= w + margin and -margin <= py <= h + margin):
                    continue

                pixel_pts.append((px, py))
                world_pts.append((x_labels[j], y_labels[i]))

        if len(pixel_pts) < 4:
            return None

        src = np.array(pixel_pts, dtype=np.float32).reshape(-1, 1, 2)
        dst = np.array(world_pts, dtype=np.float32).reshape(-1, 1, 2)

        H, mask = cv2.findHomography(src, dst, 0, 5.0)
        if H is None:
            return None

        inlier_count = int(mask.sum()) if mask is not None else len(pixel_pts)
        if inlier_count < 4:
            return None

        H_inv = np.linalg.inv(H)

        corners = np.array([
            [[0.0, 0.0]], [[COURT_WIDTH_DOUBLES, 0.0]],
            [[COURT_WIDTH_DOUBLES, COURT_LENGTH]], [[0.0, COURT_LENGTH]],
        ], dtype=np.float32)
        proj_corners = cv2.perspectiveTransform(corners, H_inv)

        n_visible = 0
        for k in range(4):
            px, py = proj_corners[k, 0]
            if -w <= px <= 2 * w and -h <= py <= 2 * h:
                n_visible += 1
        if n_visible < 2:
            return None

        area = self._polygon_area(proj_corners)
        if area < 100:
            return None

        p0 = cv2.perspectiveTransform(np.array([[[CENTER_X, NET_Y]]], dtype=np.float32), H_inv)
        ppx = cv2.perspectiveTransform(np.array([[[CENTER_X + 0.01, NET_Y]]], dtype=np.float32), H_inv)
        ppy = cv2.perspectiveTransform(np.array([[[CENTER_X, NET_Y + 0.01]]], dtype=np.float32), H_inv)

        dpx_dx = (ppx[0, 0, 0] - p0[0, 0, 0]) / 0.01
        dpy_dx = (ppx[0, 0, 1] - p0[0, 0, 1]) / 0.01
        dpx_dy = (ppy[0, 0, 0] - p0[0, 0, 0]) / 0.01
        dpy_dy = (ppy[0, 0, 1] - p0[0, 0, 1]) / 0.01

        cross = dpx_dx * dpy_dy - dpy_dx * dpx_dy

        if cross > 0:
            return None

        return H

    def _polygon_area(self, corners: np.ndarray) -> float:
        pts = corners[:, 0, :]
        n = len(pts)
        area = 0.0
        for i in range(n):
            j = (i + 1) % n
            area += pts[i, 0] * pts[j, 1]
            area -= pts[j, 0] * pts[i, 1]
        return abs(area) / 2

    def _score_homography(
        self,
        H: np.ndarray,
        dt: np.ndarray,
        frame_w: int,
        frame_h: int,
    ) -> float:
        H_inv = np.linalg.inv(H)

        total_score = 0.0
        total_weight = 0.0

        for name, p1, p2 in COURT_LINES_WORLD:
            n_pts = 40
            world_pts = np.zeros((n_pts, 1, 2), dtype=np.float32)
            for k in range(n_pts):
                t = k / max(n_pts - 1, 1)
                world_pts[k, 0, 0] = p1[0] + (p2[0] - p1[0]) * t
                world_pts[k, 0, 1] = p1[1] + (p2[1] - p1[1]) * t

            pixel_pts = cv2.perspectiveTransform(world_pts, H_inv)

            for k in range(n_pts):
                px = int(round(pixel_pts[k, 0, 0]))
                py = int(round(pixel_pts[k, 0, 1]))
                if 0 <= px < frame_w and 0 <= py < frame_h:
                    total_score += dt[py, px]
                    total_weight += 1.0

        if total_weight < 10:
            return float("inf")

        ref_points = [
            (CENTER_X, NEAR_SERVICE_Y), (CENTER_X, FAR_SERVICE_Y),
            (SINGLES_LEFT_X, NEAR_SERVICE_Y), (SINGLES_RIGHT_X, NEAR_SERVICE_Y),
            (SINGLES_LEFT_X, FAR_SERVICE_Y), (SINGLES_RIGHT_X, FAR_SERVICE_Y),
            (0.0, 0.0), (SINGLES_LEFT_X, 0.0), (SINGLES_RIGHT_X, 0.0),
            (COURT_WIDTH_DOUBLES, 0.0),
            (0.0, COURT_LENGTH), (SINGLES_LEFT_X, COURT_LENGTH),
            (SINGLES_RIGHT_X, COURT_LENGTH), (COURT_WIDTH_DOUBLES, COURT_LENGTH),
            (0.0, NET_Y), (SINGLES_LEFT_X, NET_Y), (CENTER_X, NET_Y),
            (SINGLES_RIGHT_X, NET_Y), (COURT_WIDTH_DOUBLES, NET_Y),
        ]

        ref_world = np.array(ref_points, dtype=np.float32).reshape(-1, 1, 2)
        ref_pixel = cv2.perspectiveTransform(ref_world, H_inv)

        ref_penalty = 0.0
        n_in_frame = 0
        for k in range(len(ref_pixel)):
            px, py = ref_pixel[k, 0]
            ix, iy = int(round(px)), int(round(py))
            if 0 <= ix < frame_w and 0 <= iy < frame_h:
                ref_penalty += dt[iy, ix]
                n_in_frame += 1

        line_score = total_score / total_weight
        ref_score = ref_penalty / max(n_in_frame, 1) if n_in_frame > 0 else 0

        return line_score + 2.0 * ref_score