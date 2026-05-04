"""Vanishing-point based court calibration.

When fewer than 4 court corners are visible, detect court lines via
Canny+HoughLines, cluster into 2 families (horizontal/tilted), enumerate
combinations of 2+2 lines, compute homography, and score by reprojecting
the reference court onto the edge image.

Usage:
    from tennisbotcv_minimal.vp_calib import find_homography_from_lines
    corners = find_homography_from_lines(frame)  # returns 4 pixel corners or None
"""

from __future__ import annotations

import math

import cv2
import numpy as np

# ── court constants ────────────────────────────────────────────────────

COURT_WIDTH = 8.23
COURT_LENGTH = 23.77
NET_Y = 11.885

# 4 court corners (world), ordered near-left, near-right, far-right, far-left
COURT_CORNERS_WORLD: list[tuple[float, float]] = [
    (0.0, 0.0),
    (COURT_WIDTH, 0.0),
    (COURT_WIDTH, COURT_LENGTH),
    (0.0, COURT_LENGTH),
]

# 7 reference court line segments for scoring (world coords, z=0)
REFERENCE_LINES: list[tuple[tuple[float, float], tuple[float, float]]] = [
    # baselines
    ((0.0, 0.0), (COURT_WIDTH, 0.0)),
    ((0.0, COURT_LENGTH), (COURT_WIDTH, COURT_LENGTH)),
    # sidelines
    ((0.0, 0.0), (0.0, COURT_LENGTH)),
    ((COURT_WIDTH, 0.0), (COURT_WIDTH, COURT_LENGTH)),
    # service lines
    ((0.0, NET_Y - 6.40), (COURT_WIDTH, NET_Y - 6.40)),
    ((0.0, NET_Y + 6.40), (COURT_WIDTH, NET_Y + 6.40)),
    # centre service line
    ((COURT_WIDTH / 2, NET_Y - 6.40), (COURT_WIDTH / 2, NET_Y + 6.40)),
]

# ── tunables ───────────────────────────────────────────────────────────

CANNY_LOW = 40
CANNY_HIGH = 120
HOUGH_THRESH = 50
MERGE_RHO_DIST = 15.0       # merge lines with rho within this (px)
MERGE_THETA_DEG = 3.0       # merge lines with theta within this (deg)
CLUSTER_GAP_DEG = 15.0      # min angular gap to split into 2 families
LINE_THICKNESS = 2          # drawing thickness for scoring


# =====================================================================
# public API
# =====================================================================

def find_homography_from_lines(
    frame: np.ndarray,
) -> list[tuple[float, float]] | None:
    """Detect court lines and return 4 pixel corner points.

    Uses a green colour mask (same as CourtDetector) to get clean
    court boundary edges, avoiding false line detections from net
    posts, background clutter, etc.

    Returns None if lines cannot be reliably found.
    """
    h, w = frame.shape[:2]

    # Green mask → clean boundary edges (no net posts, no noise)
    b = frame[:, :, 0].astype(np.int32)
    g = frame[:, :, 1].astype(np.int32)
    r = frame[:, :, 2].astype(np.int32)
    mask = (
        (g >= 100) & (g > r + 10) & (g > b + 10)
    ).astype(np.uint8) * 255

    # Morphological close to fill court line gaps in the mask
    close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    open_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, close_kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, open_kernel)

    # Try mask edges first (clean court boundary, works for full-court)
    edges = cv2.Canny(mask, CANNY_LOW, CANNY_HIGH)
    lines = _detect_merged_lines(edges)

    # Fall back to frame edges (needed for in-court views where green mask
    # fills the frame and the boundary edges are just the image border)
    if lines is None or len(lines) < 4:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, CANNY_LOW, CANNY_HIGH)
        lines = _detect_merged_lines(edges)

    if lines is None or len(lines) < 4:
        return None

    clusters = _cluster_two_families(lines)
    if clusters is None:
        return None
    horiz, non_horiz = clusters

    return _positional_corners(horiz, non_horiz, h, w)


# =====================================================================
# line detection & merging
# =====================================================================

def _detect_merged_lines(edges: np.ndarray) -> list[tuple[float, float, float]] | None:
    """Canny → HoughLines → merge similar.  Returns [(rho, theta, vote), ...]."""
    raw = cv2.HoughLines(edges, 1, np.pi / 180, HOUGH_THRESH)
    if raw is None or len(raw) < 4:
        return None

    lines: list[tuple[float, float, float]] = []
    for rho, theta in raw[:, 0, :]:
        # normalise theta to [0, pi)
        theta = theta % math.pi
        lines.append((float(rho), float(theta), 1.0))

    # sort by vote *descending* — keep strongest first
    lines.sort(key=lambda x: -x[2])

    merge_rho = MERGE_RHO_DIST
    merge_theta = math.radians(MERGE_THETA_DEG)

    merged: list[tuple[float, float, float]] = []
    used = [False] * len(lines)

    for i, (r1, t1, v1) in enumerate(lines):
        if used[i]:
            continue
        sum_rho = r1 * v1
        sum_sin = math.sin(t1) * v1
        sum_cos = math.cos(t1) * v1
        total_v = v1
        used[i] = True

        for j, (r2, t2, v2) in enumerate(lines):
            if used[j]:
                continue
            if abs(r1 - r2) < merge_rho and _circular_abs(t1, t2, math.pi) < merge_theta:
                sum_rho += r2 * v2
                sum_sin += math.sin(t2) * v2
                sum_cos += math.cos(t2) * v2
                total_v += v2
                used[j] = True

        avg_rho = sum_rho / total_v
        avg_theta = math.atan2(sum_sin, sum_cos) % math.pi
        merged.append((avg_rho, avg_theta, total_v))

    merged.sort(key=lambda x: -x[2])
    return merged if len(merged) >= 4 else None


def _circular_abs(a: float, b: float, period: float) -> float:
    """Absolute angular difference on a circle of given period (e.g., pi)."""
    d = abs(a - b)
    return min(d, period - d)


# =====================================================================
# clustering — dynamic angle classification
# =====================================================================

def _cluster_two_families(
    lines: list[tuple[float, float, float]],
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]] | None:
    """Split lines into horizontal (theta≈90°) and non-horizontal families.

    Court sidelines can appear at ANY angle (45° for mid-height cameras,
    63° for low cameras, 30° for high cameras).  So we use a simple split:
      theta≈90°±tol  → horizontals (y=constant: baselines, service lines)
      all others      → non-horiz (further split by theta sign)

    Returns (horizontals, non_horiz) or None if either < 2.
    """
    tol = CLUSTER_GAP_DEG
    horz: list[tuple[float, float, float]] = []
    non_horz: list[tuple[float, float, float]] = []

    for rho, theta, vote in lines:
        deg = math.degrees(theta)
        if abs(deg - 90) <= tol:
            horz.append((rho, theta, vote))
        elif abs(deg - 90) > tol:
            non_horz.append((rho, theta, vote))

    if len(horz) < 2 or len(non_horz) < 2:
        return None

    horz.sort(key=lambda x: -x[2])
    non_horz.sort(key=lambda x: -x[2])
    a = [(r, t) for r, t, _ in horz[:4]]
    b = [(r, t) for r, t, _ in non_horz[:4]]
    return a, b


# =====================================================================
# positional corner extraction
# =====================================================================

def _positional_corners(
    horiz: list[tuple[float, float]],
    non_horiz: list[tuple[float, float]],
    h: int,
    w: int,
) -> list[tuple[float, float]] | None:
    """Pick extreme horizontals (bottom/top by rho) and the best left/right
    non-horizontal lines (split by theta sign, selected by x-span).
    """
    # Sort horizontals by rho → bottom = largest rho, top = smallest
    # (For theta≈90°, rho = y coordinate)
    horiz_sorted = sorted(horiz, key=lambda x: x[0])
    h_bot = horiz_sorted[-1]
    h_top = horiz_sorted[0]

    # Select the two non-horiz lines with largest x-span (diagonal court
    # sidelines span the full vertical extent of the image).  When all
    # non-horizontals are near-vertical (sidelines appear as vertical in
    # in-court views), fall back to x-position ordering with image-edge
    # synthesis.
    def _x_span(rho: float, theta: float) -> float:
        sin_t, cos_t = math.sin(theta), math.cos(theta)
        if abs(cos_t) < 1e-3:
            return 0.0
        x_top = (rho - 0.0 * sin_t) / cos_t
        x_bot = (rho - float(h) * sin_t) / cos_t
        return abs(x_top - x_bot)

    def _x_at_mid(rho: float, theta: float) -> float:
        sin_t, cos_t = math.sin(theta), math.cos(theta)
        if abs(sin_t) < 1e-9:
            return rho / cos_t if abs(cos_t) > 1e-9 else rho
        return (rho - h / 2.0 * sin_t) / cos_t

    ranked = sorted(non_horiz, key=lambda l: -_x_span(l[0], l[1]))
    if len(ranked) < 2:
        return None

    spans = [_x_span(l[0], l[1]) for l in ranked[:2]]
    if max(spans) < 10.0:
        # No diagonal lines — all near-vertical.  For in-court views
        # the court sidelines appear as short near-vertical segments
        # near the image edges.  Use x-position from detected verticals,
        # supplemented by HoughLinesP segment endpoints when available.
        def _x_rho(rho: float, theta: float) -> float:
            cos_t = math.cos(theta)
            return rho * cos_t

        # Also scan edge image for extreme left/right edge pixels at the
        # far-baseline row (h_bot[0] ≈ y-coordinate in image) to find
        # where the court boundary actually is.
        bot_y = int(max(0, min(h - 1, h_bot[0])))

        left_x = w - 1
        right_x = 0
        for x in range(w):
            if edges[bot_y, x] > 0:
                left_x = min(left_x, x)
                right_x = max(right_x, x)

        # Prefer edge-scan pixels if they differ significantly from
        # the detected vertical-cluster centre.
        vert_sorted = sorted(non_horiz, key=lambda l: _x_rho(l[0], l[1]))
        leftmost_x = _x_rho(*vert_sorted[0])
        rightmost_x = _x_rho(*vert_sorted[-1])

        if leftmost_x > w * 0.15 and left_x < w * 0.2:
            left_candidates = [(float(left_x), 0.0)] + list(vert_sorted)
        else:
            left_candidates = list(vert_sorted)
            if leftmost_x > w * 0.15:
                left_candidates.insert(0, (0.0, 0.0))

        if rightmost_x < w * 0.85 and right_x > w * 0.8:
            right_candidates = list(vert_sorted) + [(float(right_x), 0.0)]
        else:
            right_candidates = list(vert_sorted)
            if rightmost_x < w * 0.85:
                right_candidates.append((float(w - 1), 0.0))

        t_left = min(left_candidates, key=lambda l: _x_rho(l[0], l[1]))
        t_right = max(right_candidates, key=lambda l: _x_rho(l[0], l[1]))
    else:
        # Diagonal lines present — use x-span ranking
        top2 = ranked[:2]
        top2_sorted = sorted(top2, key=lambda l: _x_at_mid(l[0], l[1]))
        t_left = top2_sorted[0]
        t_right = top2_sorted[-1]

    # Intersect: bottom-left, bottom-right, top-right, top-left
    bl = _line_intersection(*h_bot, *t_left)
    br = _line_intersection(*h_bot, *t_right)
    tr = _line_intersection(*h_top, *t_right)
    tl = _line_intersection(*h_top, *t_left)

    corners = [bl, br, tr, tl]
    if any(c is None for c in corners):
        return None
    for cx, cy in corners:
        if not (-200 <= cx <= w + 200 and -200 <= cy <= h + 200):
            return None

    return [(float(cx), float(cy)) for cx, cy in corners]


# =====================================================================
# geometry helpers
# =====================================================================

def _line_intersection(
    rho1: float, theta1: float,
    rho2: float, theta2: float,
) -> tuple[float, float] | None:
    """Intersect two infinite lines (rho, theta)."""
    cos1, sin1 = math.cos(theta1), math.sin(theta1)
    cos2, sin2 = math.cos(theta2), math.sin(theta2)
    det = cos1 * sin2 - cos2 * sin1
    if abs(det) < 1e-9:
        return None
    x = (rho1 * sin2 - rho2 * sin1) / det
    y = (rho2 * cos1 - rho1 * cos2) / det
    return (float(x), float(y))


def _project_point(
    x: float, y: float, H: np.ndarray,
) -> tuple[float, float] | None:
    """Project world point (x, y) to pixel via inverse homography."""
    pt = np.array([[x, y, 1.0]], dtype=np.float64).T
    warped = np.linalg.inv(H) @ pt
    if abs(warped[2, 0]) < 1e-9:
        return None
    u = warped[0, 0] / warped[2, 0]
    v = warped[1, 0] / warped[2, 0]
    return (float(u), float(v))
