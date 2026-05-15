"""Automatic court line detection and homography recovery.

Strategy:
1. Detect line segments via Canny + HoughLinesP
2. Cluster into 2 families using K-means on 2*angle
3. Enumerate label assignments (which family is Y/X, which lines
   map to which court lines, orientation flips)
4. Compute homography from family intersection grid
5. Score via distance transform + cross-product preference
6. Return best H

The cross-product of the Jacobian (dwx/dpx * dwy/dpy - dwy/dpx * dwx/dpy)
is the key discriminator for label orientation. For a camera on the near
side of the court, cross < 0 (far baseline at top of image).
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
CROSS_PRODUCT_PENALTY = 100.0
MIN_CROSS_MAGNITUDE = 1e-4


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
    cross_product: float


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

        cluster_methods = [
            self._cluster_by_angle_gap,
            self._cluster_kmeans,
        ]

        dt = cv2.distanceTransform(cv2.bitwise_not(edges), cv2.DIST_L2, 5)

        all_candidates: list[tuple[DetectionResult, int]] = []

        for cluster_fn in cluster_methods:
            families = cluster_fn(segments)
            if families is None or len(families) != 2:
                continue
            if len(families[0].segments) < 1 or len(families[1].segments) < 1:
                continue

            min_size = min(len(families[0].segments), len(families[1].segments))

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

                                cross = self._cross_product(H, w, h)
                                if abs(cross) < MIN_CROSS_MAGNITUDE:
                                    continue

                                if not self._orientation_consistent(H, w, h, cross, y_sorted):
                                    continue

                                score = self._score_homography(H, dt, w, h)
                                score += CROSS_PRODUCT_PENALTY if cross > 0 else 0.0

                                H_inv = np.linalg.inv(H)
                                result = DetectionResult(
                                    H=H, H_inv=H_inv,
                                    family_y=fam_y, family_x=fam_x,
                                    score=score, cross_product=cross,
                                )
                                all_candidates.append((result, min_size))

        if all_candidates:
            by_quality: list[tuple[DetectionResult, int, int]] = []
            for result, min_sz in all_candidates:
                n_int = len(result.family_y.segments) * len(result.family_x.segments)
                by_quality.append((result, min_sz, n_int))
            by_quality.sort(key=lambda x: (-x[1], -x[2], x[0].score))
            self._last_result = by_quality[0][0]
            return by_quality[0][0]

        return None

        if best_result is not None:
            self._last_result = best_result
        return best_result

    def _cross_product(self, H: np.ndarray, w: int, h: int) -> float:
        px_c = float(w) / 2
        py_c = float(h) / 2
        pts = np.array([
            [[px_c, py_c]],
            [[px_c + 1, py_c]],
            [[px_c, py_c + 1]],
        ], dtype=np.float32)
        world = cv2.perspectiveTransform(pts, H)
        dwx_dpx = world[1, 0, 0] - world[0, 0, 0]
        dwy_dpx = world[1, 0, 1] - world[0, 0, 1]
        dwx_dpy = world[2, 0, 0] - world[0, 0, 0]
        dwy_dpy = world[2, 0, 1] - world[0, 0, 1]
        return dwx_dpx * dwy_dpy - dwy_dpx * dwx_dpy

    def _orientation_consistent(
        self, H: np.ndarray, w: int, h: int, cross: float, y_labels: list[float],
    ) -> bool:
        """Check that Y-label orientation is consistent with the cross product.

        For cross < 0 (near-side camera), far baseline (large y) should be
        at the top of the image (small pixel-y), so the topmost Y-line
        (smallest mid_y) should have the LARGEST y-world value.
        For cross > 0 (far-side camera), the opposite.
        """
        if len(y_labels) < 2:
            return True
        first_y = y_labels[0]
        last_y = y_labels[-1]
        if cross < 0:
            return first_y > last_y
        else:
            return first_y < last_y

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
        hh, ww = vis.shape[:2]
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
                if (0 <= x1 < ww and 0 <= y1 < hh) or (0 <= x2 < ww and 0 <= y2 < hh):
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

        best = candidates[0]
        best_balance = 0
        for edges, segs in candidates:
            angles = [s.normalized_angle() for s in segs]
            if len(angles) < 2:
                continue
            angles_sorted = sorted(angles)
            gap = max(angles_sorted[i + 1] - angles_sorted[i] for i in range(len(angles_sorted) - 1))
            families = self._cluster_kmeans(segs)
            if families is None:
                continue
            balance = min(len(families[0].segments), len(families[1].segments))
            score = balance * 10 + len(segs) + int(gap > math.radians(15)) * 5
            if score > best_balance:
                best_balance = score
                best = (edges, segs)

        return best if best is not None else None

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
            dx_i, dy_i = seg_i.direction()

            for j in range(i + 1, len(segments_by_length)):
                if used[j]:
                    continue
                seg_j = segments_by_length[j]

                dot = abs(dx_i * seg_j.direction()[0] + dy_i * seg_j.direction()[1])
                if dot < math.cos(MERGE_ANGLE):
                    continue

                min_d = min(
                    math.hypot(seg_i.start[0] - seg_j.start[0], seg_i.start[1] - seg_j.start[1]),
                    math.hypot(seg_i.start[0] - seg_j.end[0], seg_i.start[1] - seg_j.end[1]),
                    math.hypot(seg_i.end[0] - seg_j.end[0], seg_i.end[1] - seg_j.end[1]),
                    math.hypot(seg_i.end[0] - seg_j.start[0], seg_i.end[1] - seg_j.start[1]),
                )
                if min_d < MERGE_DIST:
                    group.append(seg_j)
                    used[j] = True

            dx = sum(math.cos(s.angle_rad) for s in group)
            dy = sum(math.sin(s.angle_rad) for s in group)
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

    def _cluster_by_angle_gap(self, segments: list[LineSegment]) -> list[LineFamily] | None:
        if len(segments) < 2:
            return None

        indexed = [(s.normalized_angle(), i) for i, s in enumerate(segments)]
        indexed.sort()
        sorted_angles = [a for a, _ in indexed]
        sorted_indices = [i for _, i in indexed]

        max_gap = 0.0
        max_gap_idx = -1
        for i in range(len(sorted_angles) - 1):
            gap = sorted_angles[i + 1] - sorted_angles[i]
            if gap > max_gap:
                max_gap = gap
                max_gap_idx = i

        if max_gap_idx < 0 or max_gap < math.radians(5):
            return None

        group_a_indices = [sorted_indices[i] for i in range(max_gap_idx + 1)]
        group_b_indices = [sorted_indices[i] for i in range(max_gap_idx + 1, len(sorted_indices))]

        if not group_a_indices or not group_b_indices:
            return None

        group_a = [segments[i] for i in group_a_indices]
        group_b = [segments[i] for i in group_b_indices]

        a_mean = sum(s.normalized_angle() for s in group_a) / len(group_a)
        b_mean = sum(s.normalized_angle() for s in group_b) / len(group_b)

        group_a.sort(key=lambda s: -s.length)
        group_b.sort(key=lambda s: -s.length)

        if a_mean < b_mean:
            return [LineFamily(segments=group_a), LineFamily(segments=group_b)]
        else:
            return [LineFamily(segments=group_b), LineFamily(segments=group_a)]

    def _cluster_kmeans(self, segments: list[LineSegment]) -> list[LineFamily] | None:
        n = len(segments)
        if n < 2:
            return None

        angles_2x = [2.0 * s.angle_rad % (2 * math.pi) for s in segments]
        weights = [s.length for s in segments]
        data = np.array([[math.cos(a), math.sin(a)] for a in angles_2x])
        w_arr = np.array(weights, dtype=np.float64)

        best_sep = -1
        best_pair = (0, 1)
        for i in range(n):
            for j in range(i + 1, n):
                d = np.linalg.norm(data[i] - data[j])
                if d > best_sep:
                    best_sep = d
                    best_pair = (i, j)

        centroids = np.array([data[best_pair[0]], data[best_pair[1]]])

        for _ in range(50):
            dists = np.zeros((n, 2))
            for c in range(2):
                dists[:, c] = np.linalg.norm(data - centroids[c], axis=1)
            labels = np.argmin(dists, axis=1)
            new_centroids = np.zeros((2, 2))
            for c in range(2):
                mask = labels == c
                if mask.sum() > 0:
                    new_centroids[c] = np.average(data[mask], axis=0, weights=w_arr[mask])
                    norm = np.linalg.norm(new_centroids[c])
                    if norm > 1e-9:
                        new_centroids[c] /= norm
                else:
                    new_centroids[c] = centroids[c]
            if np.allclose(new_centroids, centroids, atol=1e-6):
                break
            centroids = new_centroids

        group_a = [segments[i] for i in range(n) if labels[i] == 0]
        group_b = [segments[i] for i in range(n) if labels[i] == 1]

        if len(group_a) < 1 or len(group_b) < 1:
            return None

        group_a.sort(key=lambda s: -s.length)
        group_b.sort(key=lambda s: -s.length)

        return [LineFamily(segments=group_a), LineFamily(segments=group_b)]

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

        H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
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
        total_dt = 0.0
        n_samples = 0

        for name, p1, p2 in COURT_LINES_WORLD:
            n_pts = 20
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
                    total_dt += dt[py, px]
                    n_samples += 1

        if n_samples < 10:
            return float("inf")

        return total_dt / n_samples