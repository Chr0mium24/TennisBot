"""Auto-detect tennis court corners from a video frame.

Uses green colour segmentation to find the court surface, then extracts
the four extreme corners from the largest contour.  Falls back to
HoughLines when the contour result is unreliable.

Algorithm:
  1. Green colour mask (court surface)
  2. Morphological close (fill court-line gaps)
  3. Largest contour → convex hull
  4. Extreme-point fit against 4 line families (2 horizontal, 2 tilted)
  5. HoughLines fallback when contour boundaries are ambiguous
  6. Consistent corner ordering: near-left, near-right, far-right, far-left
"""

from __future__ import annotations

import math

import cv2
import numpy as np

# ── Green mask tunables ────────────────────────────────────────────────
GREEN_MIN = 100
GREEN_MARGIN = 10
CLOSE_KERNEL_SIZE = 7
OPEN_KERNEL_SIZE = 3

# ── HoughLines fallback ────────────────────────────────────────────────
CANNY_LOW = 50
CANNY_HIGH = 150
HOUGH_THRESH = 60
ANGLE_TOLERANCE_DEG = 15.0


class CourtDetector:
    def __init__(
        self,
        green_min: int = GREEN_MIN,
        green_margin: int = GREEN_MARGIN,
    ) -> None:
        self.green_min = green_min
        self.green_margin = green_margin

    def detect(self, frame: np.ndarray) -> list[tuple[float, float]] | None:
        h, w = frame.shape[:2]
        mask = self._green_mask(frame)

        corners = self._extreme_corners(mask, h, w)
        if corners is not None:
            return corners

        return self._hough_fallback(frame, mask, h, w)

    # ── green mask ─────────────────────────────────────────────────

    def _green_mask(self, frame: np.ndarray) -> np.ndarray:
        b = frame[:, :, 0].astype(np.int32)
        g = frame[:, :, 1].astype(np.int32)
        r = frame[:, :, 2].astype(np.int32)
        mask = (
            (g >= self.green_min)
            & (g > r + self.green_margin)
            & (g > b + self.green_margin)
        ).astype(np.uint8) * 255
        ck = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (CLOSE_KERNEL_SIZE, CLOSE_KERNEL_SIZE))
        ok = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (OPEN_KERNEL_SIZE, OPEN_KERNEL_SIZE))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, ck)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, ok)
        return mask

    # ── extreme-corners from contour ───────────────────────────────

    def _extreme_corners(
        self, mask: np.ndarray, h: int, w: int
    ) -> list[tuple[float, float]] | None:
        """Simplify largest contour using iterative vertex culling to exactly 4."""
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None
        largest = max(contours, key=cv2.contourArea)
        if cv2.contourArea(largest) < 500:
            return None

        perim = cv2.arcLength(largest, True)

        # Step 1: moderate simplification for a manageable vertex count (4-10)
        best = None
        for frac in (0.01, 0.015, 0.02, 0.025, 0.03, 0.04, 0.05):
            approx = cv2.approxPolyDP(largest, frac * perim, True)
            n = len(approx)
            if n == 4:
                corners = self._order_corners(approx.reshape(4, 2).astype(np.float32), h, w)
                if corners and not _corners_on_image_edge(corners, w, h):
                    return corners
            if 4 < n <= 12 and best is None:
                best = approx.reshape(-1, 2).astype(np.float64)

        if best is None:
            return None

        # Step 2: iteratively cull the least significant vertex until 4 remain
        pts = self._cull_to_4(best, h, w)
        if pts is None or len(pts) != 4:
            return None
        corners = self._order_corners(pts.astype(np.float32), h, w)
        if corners and _corners_on_image_edge(corners, w, h):
            return None
        return corners

    @staticmethod
    def _cull_to_4(pts: np.ndarray, h: int, w: int) -> np.ndarray | None:
        """Remove the vertex with smallest perpendicular distance to the
        line through its neighbours.  Repeat until exactly 4 remain."""
        pts = pts.copy()
        while len(pts) > 4:
            n = len(pts)
            min_dist = float("inf")
            min_i = 0
            for i in range(n):
                prev = pts[(i - 1) % n]
                curr = pts[i]
                nxt = pts[(i + 1) % n]
                d = _point_line_distance(curr, prev, nxt)
                if d < min_dist:
                    min_dist = d
                    min_i = i
            pts = np.delete(pts, min_i, axis=0)
        return pts

    @staticmethod
    def _order_corners(
        pts: np.ndarray, h: int, w: int
    ) -> list[tuple[float, float]] | None:
        """Sort into: near-left, near-right, far-right, far-left."""
        y_sorted = pts[np.argsort(pts[:, 1])]
        near = y_sorted[2:]  # bottom 2 (bigger y)
        far = y_sorted[:2]   # top 2 (smaller y)
        n_left, n_right = _sort_pair_x(near[0], near[1])
        f_left, f_right = _sort_pair_x(far[0], far[1])
        corners = [
            (float(n_left[0]), float(n_left[1])),
            (float(n_right[0]), float(n_right[1])),
            (float(f_right[0]), float(f_right[1])),
            (float(f_left[0]), float(f_left[1])),
        ]
        for cx, cy in corners:
            if not (-50 <= cx <= w + 50 and -50 <= cy <= h + 50):
                return None
        return corners

    # ── HoughLines fallback ────────────────────────────────────────

    def _hough_fallback(
        self, frame: np.ndarray, mask: np.ndarray, h: int, w: int
    ) -> list[tuple[float, float]] | None:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, CANNY_LOW, CANNY_HIGH)
        lines = cv2.HoughLines(edges, 1, np.pi / 180, HOUGH_THRESH)
        if lines is None or len(lines) < 4:
            return None

        tol = math.radians(ANGLE_TOLERANCE_DEG)
        horiz: list[tuple[float, float]] = []
        tilted: list[tuple[float, float]] = []

        for rho, theta in lines[:, 0, :]:
            if theta < 0:
                theta += math.pi
            if theta >= math.pi:
                theta -= math.pi
            if theta < tol or theta > math.pi - tol:
                horiz.append((rho, theta))
            else:
                tilted.append((rho, theta))

        # Synthesise boundary lines when court touches image edge
        if len(horiz) < 2 and np.any(mask[h - 1, :]):
            horiz.append((float(h - 1), 0.0))
        if len(horiz) < 2 and np.any(mask[0, :]):
            horiz.append((0.0, 0.0))
        if len(tilted) < 2 and np.any(mask[:, 0]):
            tilted.append((0.0, math.pi / 2))
        if len(tilted) < 2 and np.any(mask[:, w - 1]):
            tilted.append((float(w - 1), math.pi / 2))

        if len(horiz) < 2 or len(tilted) < 2:
            return None

        left_tilted = [x for x in tilted if x[1] < math.pi / 2]
        right_tilted = [x for x in tilted if x[1] >= math.pi / 2]
        if len(left_tilted) < 1 or len(right_tilted) < 1:
            return None

        horiz.sort(key=lambda x: x[0])
        bottom_line = horiz[-1]
        top_line = horiz[0]

        mid_y = h / 2.0
        left_tilted.sort(key=lambda x: _x_at_y(x[0], x[1], mid_y))
        right_tilted.sort(key=lambda x: _x_at_y(x[0], x[1], mid_y), reverse=True)
        left_line = left_tilted[0]
        right_line = right_tilted[0]

        bl = _line_intersection(bottom_line[0], bottom_line[1],
                                 left_line[0], left_line[1], h, w)
        br = _line_intersection(bottom_line[0], bottom_line[1],
                                 right_line[0], right_line[1], h, w)
        tr = _line_intersection(top_line[0], top_line[1],
                                 right_line[0], right_line[1], h, w)
        tl = _line_intersection(top_line[0], top_line[1],
                                 left_line[0], left_line[1], h, w)

        corners = [bl, br, tr, tl]
        if any(c is None for c in corners):
            return None
        for cx, cy in corners:
            if not (-100 <= cx <= w + 100 and -100 <= cy <= h + 100):
                return None
        return [(float(cx), float(cy)) for cx, cy in corners]


# ── helpers ────────────────────────────────────────────────────────────

def _sort_pair_x(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if a[0] <= b[0]:
        return a, b
    return b, a


def _point_line_distance(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    """Perpendicular distance from point p to the infinite line through a and b."""
    ab = b - a
    ap = p - a
    cross = abs(ab[0] * ap[1] - ab[1] * ap[0])
    return float(cross / (np.hypot(ab[0], ab[1]) + 1e-12))

def _line_intersection(
    rho1: float, theta1: float,
    rho2: float, theta2: float,
    h: int, w: int,
) -> tuple[float, float] | None:
    cos1, sin1 = math.cos(theta1), math.sin(theta1)
    cos2, sin2 = math.cos(theta2), math.sin(theta2)
    det = cos1 * sin2 - cos2 * sin1
    if abs(det) < 1e-9:
        return None
    x = (rho1 * sin2 - rho2 * sin1) / det
    y = (rho2 * cos1 - rho1 * cos2) / det
    if -200 <= x <= w + 200 and -200 <= y <= h + 200:
        return (float(x), float(y))
    return None


def _x_at_y(rho: float, theta: float, y: float) -> float:
    sin_t, cos_t = math.sin(theta), math.cos(theta)
    if abs(sin_t) < 1e-9:
        return float("inf")
    return (rho - y * sin_t) / cos_t


def _corners_on_image_edge(
    corners: list[tuple[float, float]], w: int, h: int, margin: int = 5
) -> bool:
    """True when 2+ corners lie on the *same* image edge — indicating the
    court contour follows the image boundary rather than a court line.

    A corner legitimately touching one edge (e.g. near-right at x≈w) is
    fine; the problem is when two corners are on the same edge, meaning
    the green-mask boundary IS the image border.
    """
    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]
    left_near = sum(1 for x in xs if x < margin)
    right_near = sum(1 for x in xs if x > w - margin)
    top_near = sum(1 for y in ys if y < margin)
    bottom_near = sum(1 for y in ys if y > h - margin)
    return left_near >= 2 or right_near >= 2 or top_near >= 2 or bottom_near >= 2


# ── public API ─────────────────────────────────────────────────────────

def detect_court_corners(
    frame: np.ndarray,
    debug: bool = False,
    debug_viz: np.ndarray | None = None,
) -> list[tuple[float, float]] | None:
    detector = CourtDetector()
    result = detector.detect(frame)
    if debug and debug_viz is not None and result is not None:
        for cx, cy in result:
            cv2.circle(debug_viz, (int(cx), int(cy)), 6, (0, 0, 255), -1)
            cv2.circle(debug_viz, (int(cx), int(cy)), 8, (255, 255, 255), 1)
        cv2.imshow("corners", debug_viz)
        cv2.waitKey(0)
        cv2.destroyAllWindows()
    return result
