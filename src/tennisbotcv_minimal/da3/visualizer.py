from __future__ import annotations

import logging

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class Visualizer:
    """Utilities for overlaying depth information on debug frames."""

    def __init__(self, colormap: int = cv2.COLORMAP_TURBO) -> None:
        self.colormap = colormap

    # --------------------------------------------------------------------- #
    # Public API
    # --------------------------------------------------------------------- #

    def overlay_depth_map(
        self,
        source_bgr: np.ndarray,
        depth_map: np.ndarray,
        alpha: float = 0.4,
    ) -> np.ndarray:
        """Blend a coloured depth heatmap on top of the original frame.

        Parameters
        ----------
        source_bgr:
            Original ``(H, W, 3)`` BGR frame.
        depth_map:
            ``(1, h, w)`` or ``(h, w)`` float depth map (low resolution).
        alpha:
            Opacity of the overlay (0 = invisible, 1 = fully opaque).

        Returns
        -------
        Blended ``(H, W, 3)`` BGR image.
        """
        if depth_map.ndim == 3:
            depth_map = depth_map[0]

        h, w = source_bgr.shape[:2]
        # Upsample depth map to source resolution
        depth_up = cv2.resize(depth_map, (w, h), interpolation=cv2.INTER_LINEAR)

        # Normalise to [0, 255] for colour mapping
        d_min, d_max = depth_up.min(), depth_up.max()
        if d_max > d_min:
            depth_norm = ((depth_up - d_min) / (d_max - d_min) * 255).astype(np.uint8)
        else:
            depth_norm = np.zeros_like(depth_up, dtype=np.uint8)

        depth_colour = cv2.applyColorMap(depth_norm, self.colormap)
        blended = cv2.addWeighted(source_bgr, 1.0 - alpha, depth_colour, alpha, 0)
        return blended

    def draw_detection(
        self,
        image_bgr: np.ndarray,
        px: float,
        py: float,
        depth: float,
        x_world: float | None = None,
        y_world: float | None = None,
        z_world: float | None = None,
        confidence: float = 1.0,
        radius: int = 6,
    ) -> np.ndarray:
        """Draw a circle + text label at a detection location."""
        ix, iy = int(px), int(py)
        colour = self._confidence_colour(confidence)
        cv2.circle(image_bgr, (ix, iy), radius, colour, -1)
        cv2.circle(image_bgr, (ix, iy), radius + 2, (255, 255, 255), 1)

        if x_world is not None and y_world is not None and z_world is not None:
            label = f"D={depth:.2f}  X={x_world:.1f} Y={y_world:.1f} Z={z_world:.1f}"
        else:
            label = f"D={depth:.2f}  ({px:.0f},{py:.0f})"
        cv2.putText(
            image_bgr,
            label,
            (ix + 10, iy - 10),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            colour,
            1,
            cv2.LINE_AA,
        )
        return image_bgr

    def draw_status_bar(
        self,
        image_bgr: np.ndarray,
        frame_id: int,
        num_detections: int,
    ) -> np.ndarray:
        """Draw a small status bar at the bottom of the frame."""
        h, w = image_bgr.shape[:2]
        bar_h = 24
        overlay = image_bgr.copy()
        cv2.rectangle(overlay, (0, h - bar_h), (w, h), (0, 0, 0), -1)
        text = f"Frame {frame_id}  |  Detections: {num_detections}"
        cv2.putText(
            overlay,
            text,
            (10, h - 6),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
        return cv2.addWeighted(image_bgr, 0.7, overlay, 0.3, 0)

    # --------------------------------------------------------------------- #
    # Internal helpers
    # --------------------------------------------------------------------- #

    @staticmethod
    def _confidence_colour(confidence: float) -> tuple[int, int, int]:
        """Green (high conf) → Red (low conf)."""
        g = int(255 * confidence)
        r = int(255 * (1.0 - confidence))
        return (0, g, r)
