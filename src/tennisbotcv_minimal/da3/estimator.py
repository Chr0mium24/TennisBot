from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import torch

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from depth_anything_3.api import DepthAnything3 as _DepthAnything3


class Da3Estimator:
    """Thin wrapper around Depth Anything 3 (DA3) for single-image depth inference.

    Supports both *relative* (DA3-LARGE) and *metric* (DA3METRIC-LARGE) variants.
    The model internally resizes the input to ``process_res`` (default 504 px on
    the long side) and returns a depth map at a lower resolution (typically
    280×504 for a 1080×1920 source).  The wrapper records the exact scaling
    factors so downstream code can map pixels back and forth.
    """

    def __init__(
        self,
        model_path: str,
        device: str | torch.device = "cuda",
        process_res: int = 504,
        relative: bool = False,
    ) -> None:
        self.model_path = Path(model_path)
        self.device = torch.device(device)
        self.process_res = process_res
        self.relative = relative

        # Lazy import so the rest of the package can be imported even when DA3
        # is not installed (e.g. on CPU-only CI nodes).
        from depth_anything_3.api import DepthAnything3  # type: ignore[import-untyped]

        self._model: _DepthAnything3 = DepthAnything3.from_pretrained(str(self.model_path)).to(self.device)  # type: ignore[no-any-return]
        self._last_scale_x = 1.0
        self._last_scale_y = 1.0
        self._last_depth_h = 0
        self._last_depth_w = 0

    # --------------------------------------------------------------------- #
    # Public API
    # --------------------------------------------------------------------- #

    def infer(self, image_rgb: np.ndarray) -> dict:
        """Run depth inference on a single RGB image.

        Parameters
        ----------
        image_rgb:
            ``(H, W, 3)`` uint8 array in RGB order.

        Returns
        -------
        dict with keys:
            - ``depth``        – ``(1, h, w)`` float32 depth map (relative or metric)
            - ``intrinsics``   – estimated ``(3, 3)`` intrinsics from DA3 (relative
              variant only), or ``None`` for metric variant.
            - ``scale_x``      – ``W / w``  (source → depth map)
            - ``scale_y``      – ``H / h``
            - ``source_h``     – original image height
            - ``source_w``     – original image width
        """
        h, w = image_rgb.shape[:2]
        pred = self._model.inference([image_rgb], process_res=self.process_res)

        depth = pred.depth  # (1, h_d, w_d)
        intrinsics = pred.intrinsics  # (3, 3) or None

        _, h_d, w_d = depth.shape
        self._last_scale_x = w / w_d
        self._last_scale_y = h / h_d
        self._last_depth_h = h_d
        self._last_depth_w = w_d

        return {
            "depth": depth,
            "intrinsics": intrinsics,
            "scale_x": self._last_scale_x,
            "scale_y": self._last_scale_y,
            "source_h": h,
            "source_w": w,
        }

    def depth_at_pixel(self, depth_map: np.ndarray, px: float, py: float) -> float:
        """Look up depth at a *source-resolution* pixel coordinate.

        Performs nearest-neighbour sampling on the low-res depth map.  If the
        coordinate falls outside the depth map bounds returns ``nan``.
        """
        dx = int(px / self._last_scale_x)
        dy = int(py / self._last_scale_y)
        if not (0 <= dy < self._last_depth_h and 0 <= dx < self._last_depth_w):
            return float("nan")
        return float(depth_map[0, dy, dx])

    def depth_in_bbox(
        self,
        depth_map: np.ndarray,
        bbox_x: float,
        bbox_y: float,
        bbox_w: float,
        bbox_h: float,
        method: str = "median",
    ) -> float:
        """Aggregate depth inside a source-resolution bounding box.

        The bbox is first mapped to the depth-map coordinate system and then
        cropped.  Supported ``method`` values: ``median`` (default), ``mean``,
        ``min``, ``max``, ``centre``.
        """
        x0 = int(bbox_x / self._last_scale_x)
        y0 = int(bbox_y / self._last_scale_y)
        x1 = int((bbox_x + bbox_w) / self._last_scale_x) + 1
        y1 = int((bbox_y + bbox_h) / self._last_scale_y) + 1

        x0 = max(0, min(x0, self._last_depth_w))
        x1 = max(0, min(x1, self._last_depth_w))
        y0 = max(0, min(y0, self._last_depth_h))
        y1 = max(0, min(y1, self._last_depth_h))

        if x0 >= x1 or y0 >= y1:
            return float("nan")

        crop = depth_map[0, y0:y1, x0:x1]
        if crop.size == 0:
            return float("nan")

        if method == "median":
            return float(np.median(crop))
        if method == "mean":
            return float(crop.mean())
        if method == "min":
            return float(crop.min())
        if method == "max":
            return float(crop.max())
        if method == "centre":
            cy = (y0 + y1 - 1) // 2
            cx = (x0 + x1 - 1) // 2
            return float(depth_map[0, cy, cx])
        raise ValueError(f"Unknown aggregation method: {method}")
