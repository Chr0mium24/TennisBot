"""Deep learning-based tennis court keypoint detector.

Uses a TrackNet-style CNN to detect 14 court keypoints from an image,
then computes a homography mapping pixel coordinates to world coordinates.

The model is from https://github.com/yastrebksv/TennisCourtDetector

14 keypoints in order:
  0: left doubles sideline × near baseline  → (0.0, 0.0)
  1: right doubles sideline × near baseline → (10.97, 0.0)
  2: left doubles sideline × far baseline   → (0.0, 23.77)
  3: right doubles sideline × far baseline  → (10.97, 23.77)
  4: left singles sideline × near baseline  → (1.37, 0.0)
  5: left singles sideline × far baseline   → (1.37, 23.77)
  6: right singles sideline × near baseline → (9.60, 0.0)
  7: right singles sideline × far baseline  → (9.60, 23.77)
  8: left singles sideline × near service line → (1.37, 5.485)
  9: right singles sideline × near service line → (9.60, 5.485)
 10: left singles sideline × far service line  → (1.37, 18.275)
 11: right singles sideline × far service line → (9.60, 18.275)
 12: center service line × near service line   → (5.485, 5.485)
 13: center service line × far service line    → (5.485, 18.275)

Usage:
    from tennisbotcv_minimal.court_keypoint_detector import CourtKeypointDetector
    detector = CourtKeypointDetector(model_path='models/court_detector/tennis_court_detector.pth')
    result = detector.detect(frame)
    if result is not None:
        H = result.H          # pixel → world homography
        H_inv = result.H_inv  # world → pixel homography
        keypoints = result.keypoints  # list of 14 (x, y) or None
        debug = detector.draw_keypoints(frame, result)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_PATH = REPO_ROOT / "models" / "court_detector" / "tennis_court_detector.pth"

COURT_WIDTH_DOUBLES = 10.97
COURT_LENGTH = 23.77
SINGLES_LEFT_X = 1.37
SINGLES_RIGHT_X = 9.60
CENTER_X = 5.485
NEAR_SERVICE_Y = 5.485
FAR_SERVICE_Y = 18.275
NET_Y = 11.885

KEYPOINT_WORLD_COORDS: list[tuple[float, float]] = [
    (0.0, 0.0),
    (COURT_WIDTH_DOUBLES, 0.0),
    (0.0, COURT_LENGTH),
    (COURT_WIDTH_DOUBLES, COURT_LENGTH),
    (SINGLES_LEFT_X, 0.0),
    (SINGLES_LEFT_X, COURT_LENGTH),
    (SINGLES_RIGHT_X, 0.0),
    (SINGLES_RIGHT_X, COURT_LENGTH),
    (SINGLES_LEFT_X, NEAR_SERVICE_Y),
    (SINGLES_RIGHT_X, NEAR_SERVICE_Y),
    (SINGLES_LEFT_X, FAR_SERVICE_Y),
    (SINGLES_RIGHT_X, FAR_SERVICE_Y),
    (CENTER_X, NEAR_SERVICE_Y),
    (CENTER_X, FAR_SERVICE_Y),
]

KEYPOINT_NAMES: list[str] = [
    "near_baseline_left_doubles",
    "near_baseline_right_doubles",
    "far_baseline_left_doubles",
    "far_baseline_right_doubles",
    "near_baseline_left_singles",
    "far_baseline_left_singles",
    "near_baseline_right_singles",
    "far_baseline_right_singles",
    "near_service_left_singles",
    "near_service_right_singles",
    "far_service_left_singles",
    "far_service_right_singles",
    "near_service_center",
    "far_service_center",
]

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

INPUT_WIDTH = 640
INPUT_HEIGHT = 360
HEATMAP_THRESHOLD = 170
HOUGH_MIN_RADIUS = 10
HOUGH_MAX_RADIUS = 30
MIN_KEYPOINTS_FOR_HOMOGRAPHY = 4


@dataclass
class KeypointResult:
    keypoints: list[tuple[float, float] | None]
    H: np.ndarray
    H_inv: np.ndarray
    num_detected: int
    mean_distance: float


class CourtKeypointDetector:
    def __init__(self, model_path: str | Path | None = None, device: str | None = None):
        if model_path is None:
            model_path = DEFAULT_MODEL_PATH
        self.model_path = Path(model_path)

        if device is None:
            try:
                import torch
                self.device = "cuda" if torch.cuda.is_available() else "cpu"
            except Exception:
                self.device = "cpu"
        else:
            self.device = device

        self._model = None

    def _load_model(self):
        if self._model is not None:
            return
        import torch
        sys_path = str(REPO_ROOT / "src")
        import importlib
        tracknet_spec = importlib.util.find_spec("tennisbotcv_minimal.tracknet")
        if tracknet_spec is None:
            import sys
            sys.path.insert(0, str(REPO_ROOT / "src"))
        from tennisbotcv_minimal.tracknet import BallTrackerNet

        self._model = BallTrackerNet(out_channels=15)
        state_dict = torch.load(str(self.model_path), map_location=self.device, weights_only=True)
        self._model.load_state_dict(state_dict)
        self._model.eval()
        self._model.to(self.device)

    def detect(self, frame: np.ndarray) -> KeypointResult | None:
        self._load_model()

        import torch
        import torch.nn.functional as F

        h, w = frame.shape[:2]
        scale_x = w / INPUT_WIDTH
        scale_y = h / INPUT_HEIGHT

        img = cv2.resize(frame, (INPUT_WIDTH, INPUT_HEIGHT))
        inp = (img.astype(np.float32) / 255.0)
        inp = np.rollaxis(inp, 2, 0)
        inp_tensor = torch.tensor(inp).unsqueeze(0).float().to(self.device)

        with torch.no_grad():
            out = self._model(inp_tensor)[0]
        pred = F.sigmoid(out).detach().cpu().numpy()

        keypoints: list[tuple[float, float] | None] = []
        for kps_num in range(14):
            heatmap = (pred[kps_num] * 255).astype(np.uint8)
            x_pred, y_pred = self._postprocess(heatmap)
            if x_pred is not None and y_pred is not None:
                x_pred *= scale_x
                y_pred *= scale_y
                x_pred, y_pred = self._refine_keypoint(frame, x_pred, y_pred)
            keypoints.append((x_pred, y_pred) if x_pred is not None else None)

        H, H_inv, mean_dist = self._compute_homography(keypoints)
        if H is None:
            return None

        num_detected = sum(1 for kp in keypoints if kp is not None)

        return KeypointResult(
            keypoints=keypoints,
            H=H,
            H_inv=H_inv,
            num_detected=num_detected,
            mean_distance=mean_dist,
        )

    def _postprocess(self, heatmap: np.ndarray) -> tuple[float | None, float | None]:
        ret, heatmap_bin = cv2.threshold(heatmap, HEATMAP_THRESHOLD, 255, cv2.THRESH_BINARY)
        if not ret or cv2.countNonZero(heatmap_bin) == 0:
            return None, None

        circles = cv2.HoughCircles(
            heatmap_bin,
            cv2.HOUGH_GRADIENT,
            dp=1,
            minDist=20,
            param1=50,
            param2=2,
            minRadius=HOUGH_MIN_RADIUS,
            maxRadius=HOUGH_MAX_RADIUS,
        )
        if circles is not None and len(circles) > 0:
            x = circles[0][0][0] * 2
            y = circles[0][0][1] * 2
            return float(x), float(y)

        ys, xs = np.where(heatmap_bin > 0)
        if len(xs) == 0:
            return None, None
        x = float(np.mean(xs)) * 2
        y = float(np.mean(ys)) * 2
        return x, y

    def _refine_keypoint(
        self, img: np.ndarray, x: float, y: float, crop_size: int = 40
    ) -> tuple[float, float]:
        img_h, img_w = img.shape[:2]
        x_int, y_int = int(round(x)), int(round(y))

        x_min = max(x_int - crop_size, 0)
        x_max = min(x_int + crop_size, img_w)
        y_min = max(y_int - crop_size, 0)
        y_max = min(y_int + crop_size, img_h)

        crop = img[y_min:y_max, x_min:x_max]
        if crop.size == 0:
            return x, y

        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 100, 200)
        lines = cv2.HoughLinesP(
            edges, 1, np.pi / 180, 15,
            minLineLength=5, maxLineGap=20,
        )

        if lines is None or len(lines) < 2:
            return x, y

        valid_lines = []
        for line in lines:
            x1, y1, x2, y2 = line[0]
            length = math.hypot(x2 - x1, y2 - y1)
            if length > 3:
                valid_lines.append(line[0])

        if len(valid_lines) < 2:
            return x, y

        best_intersection = None
        best_dist = float("inf")
        for i in range(len(valid_lines)):
            for j in range(i + 1, len(valid_lines)):
                x1, y1, x2, y2 = valid_lines[i]
                x3, y3, x4, y4 = valid_lines[j]

                denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
                if abs(denom) < 0.5:
                    continue

                t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
                ix = x1 + t * (x2 - x1)
                iy = y1 + t * (y2 - y1)

                if 0 <= ix < crop.shape[1] and 0 <= iy < crop.shape[0]:
                    d = math.hypot(ix - (x - x_min), iy - (y - y_min))
                    if d < best_dist:
                        best_dist = d
                        best_intersection = (ix + x_min, iy + y_min)

        if best_intersection is not None:
            return best_intersection

        return x, y

    def _compute_homography(
        self, keypoints: list[tuple[float, float] | None]
    ) -> tuple[np.ndarray | None, np.ndarray | None, float]:
        court_conf_indices = [
            [0, 1, 2, 3],
            [4, 6, 5, 7],
            [4, 1, 5, 3],
            [0, 6, 2, 7],
            [8, 9, 10, 11],
            [8, 9, 5, 7],
            [4, 6, 10, 11],
            [6, 1, 7, 3],
            [0, 4, 2, 5],
            [8, 12, 10, 13],
            [12, 9, 13, 11],
            [10, 11, 5, 7],
        ]

        best_H = None
        best_H_inv = None
        best_dist = float("inf")

        for indices in court_conf_indices:
            pixel_pts = []
            world_pts = []
            valid = True
            for idx in indices:
                if keypoints[idx] is None:
                    valid = False
                    break
                pixel_pts.append(keypoints[idx])
                world_pts.append(KEYPOINT_WORLD_COORDS[idx])

            if not valid or len(pixel_pts) < 4:
                continue

            src = np.array(pixel_pts, dtype=np.float32)
            dst = np.array(world_pts, dtype=np.float32)

            H, mask = cv2.findHomography(src, dst, 0)
            if H is None:
                continue

            reprojected = cv2.perspectiveTransform(src.reshape(-1, 1, 2), H)
            reproj_dists = []
            for in_idx in range(len(indices)):
                if mask is not None and mask[in_idx][0] == 0:
                    continue
                dx = reprojected[in_idx, 0, 0] - dst[in_idx][0]
                dy = reprojected[in_idx, 0, 1] - dst[in_idx][1]
                reproj_dists.append(math.hypot(dx, dy))

            if not reproj_dists:
                continue

            mean_dist = sum(reproj_dists) / len(reproj_dists)
            if mean_dist < best_dist:
                best_dist = mean_dist
                best_H = H
                best_H_inv = np.linalg.inv(H)

        if best_H is None:
            return None, None, float("inf")

        return best_H, best_H_inv, best_dist

    def draw_keypoints(
        self,
        frame: np.ndarray,
        result: KeypointResult,
        draw_lines: bool = True,
        color: tuple[int, int, int] = (0, 255, 0),
        thickness: int = 2,
    ) -> np.ndarray:
        vis = frame.copy()

        for i, kp in enumerate(result.keypoints):
            if kp is not None:
                x, y = int(round(kp[0])), int(round(kp[1]))
                cv2.circle(vis, (x, y), 6, color, -1)
                cv2.putText(vis, str(i), (x + 8, y - 4),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1)

        if draw_lines and result.H_inv is not None:
            for name, p1, p2 in COURT_LINES_WORLD:
                n_pts = 50
                world_pts = np.zeros((n_pts, 1, 2), dtype=np.float32)
                for k in range(n_pts):
                    t = k / max(n_pts - 1, 1)
                    world_pts[k, 0, 0] = p1[0] + (p2[0] - p1[0]) * t
                    world_pts[k, 0, 1] = p1[1] + (p2[1] - p1[1]) * t
                pixel_pts = cv2.perspectiveTransform(world_pts, result.H_inv)

                hh, ww = vis.shape[:2]
                for k in range(n_pts - 1):
                    x1 = int(round(pixel_pts[k, 0, 0]))
                    y1 = int(round(pixel_pts[k, 0, 1]))
                    x2 = int(round(pixel_pts[k + 1, 0, 0]))
                    y2 = int(round(pixel_pts[k + 1, 0, 1]))
                    if (0 <= x1 < ww and 0 <= y1 < hh) or (0 <= x2 < ww and 0 <= y2 < hh):
                        cv2.line(vis, (x1, y1), (x2, y2), color, thickness)

        cv2.putText(vis, f"Detected: {result.num_detected}/14", (10, 30),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
        cv2.putText(vis, f"Mean dist: {result.mean_distance:.2f}", (10, 60),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)

        return vis