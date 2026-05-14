from __future__ import annotations

import logging

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class CameraParams:
    """Approximate intrinsic parameters inferred from court calibration points.

    We assume a pin-hole camera looking at a planar court (Z = 0).
    From the 4 pixel↔world correspondences we:

    1. Fit a ground-plane homography H (world → pixel).
    2. Extract the focal length ``f`` by exploiting the orthonormality of the
       first two columns of the rotation matrix (the standard planar-calibration
       constraint:  h₁ᵀK⁻ᵀK⁻¹h₂ = 0  and  h₁ᵀK⁻ᵀK⁻¹h₁ = h₂ᵀK⁻ᵀK⁻¹h₂).
    3. Use the principal point as the image centre.

    This is only an **approximation** – real lenses have distortion – but it
    is far better than the raw ``decomposeHomographyMat`` fallback.
    """

    def __init__(
        self,
        pixel_points: list[tuple[float, float]],
        world_points: list[tuple[float, float]],
        image_width: int,
        image_height: int,
        focal_length_px: float | None = None,
    ) -> None:
        if len(pixel_points) < 4 or len(world_points) < 4:
            raise ValueError("At least 4 point pairs are required to infer intrinsics")
        self.image_width = image_width
        self.image_height = image_height
        self._pixel_points = pixel_points
        self._world_points = world_points
        self._fx: float | None = None
        self._fy: float | None = None
        self._cx: float | None = None
        self._cy: float | None = None

        if focal_length_px is not None:
            self._fx = float(focal_length_px)
            self._fy = float(focal_length_px)
            self._cx = image_width / 2.0
            self._cy = image_height / 2.0
            logger.info(
                "CameraParams overridden: fx=%.1f, fy=%.1f, cx=%.1f, cy=%.1f",
                self._fx, self._fy, self._cx, self._cy,
            )
        else:
            self._solve()

    # --------------------------------------------------------------------- #
    # Properties
    # --------------------------------------------------------------------- #

    @property
    def fx(self) -> float:
        if self._fx is None:
            raise RuntimeError("Camera parameters have not been solved")
        return self._fx

    @property
    def fy(self) -> float:
        if self._fy is None:
            raise RuntimeError("Camera parameters have not been solved")
        return self._fy

    @property
    def cx(self) -> float:
        if self._cx is None:
            raise RuntimeError("Camera parameters have not been solved")
        return self._cx

    @property
    def cy(self) -> float:
        if self._cy is None:
            raise RuntimeError("Camera parameters have not been solved")
        return self._cy

    @property
    def intrinsics_matrix(self) -> np.ndarray:
        """3×3 K matrix in *source-resolution* pixel units."""
        return np.array(
            [
                [self.fx, 0.0, self.cx],
                [0.0, self.fy, self.cy],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )

    # --------------------------------------------------------------------- #
    # Solving
    # --------------------------------------------------------------------- #

    def _solve(self) -> None:
        src = np.array([list(p) for p in self._pixel_points], dtype=np.float32)
        dst = np.array([list(p) for p in self._world_points], dtype=np.float32)

        H, _mask = cv2.findHomography(dst, src)  # world → pixel
        if H is None:
            raise ValueError("Failed to compute homography from calibration points")

        H = H / H[2, 2]

        # Principal point at image centre
        cx = self.image_width / 2.0
        cy = self.image_height / 2.0

        # --- Focal-length estimation from orthogonality constraints ---
        # For a planar scene:  H = K [r1 r2 t]
        #   r1 = K^-1 h1,   r2 = K^-1 h2
        #   r1^T r2 = 0     (orthogonality)
        #   ||r1|| = ||r2|| (equal length)
        #
        # With K = diag(f, f, 1) * with principal point (cx, cy):
        #   K^-1 = [[1/f, 0, -cx/f], [0, 1/f, -cy/f], [0,0,1]]
        #
        # Orthogonality =>  A/f^2 + B = 0  =>  f^2 = -A/B
        # where A = (h1x - h3x*cx)(h2x - h3x*cx) + (h1y - h3y*cy)(h2y - h3y*cy)
        #       B = h3x * h3y
        #
        # Equal-length =>  C1/f^2 + h3x^2 = C2/f^2 + h3y^2
        # =>  f^2 = (C1 - C2) / (h3y^2 - h3x^2)
        # where C1 = (h1x - h3x*cx)^2 + (h1y - h3y*cy)^2
        #       C2 = (h2x - h3x*cx)^2 + (h2y - h3y*cy)^2

        h1 = H[:, 0]  # column 1
        h2 = H[:, 1]  # column 2

        A = (h1[0] - h1[2] * cx) * (h2[0] - h2[2] * cx) + \
            (h1[1] - h1[2] * cy) * (h2[1] - h2[2] * cy)
        B = h1[2] * h2[2]

        C1 = (h1[0] - h1[2] * cx) ** 2 + (h1[1] - h1[2] * cy) ** 2
        C2 = (h2[0] - h2[2] * cx) ** 2 + (h2[1] - h2[2] * cy) ** 2
        denom = h2[2] ** 2 - h1[2] ** 2

        f2_ortho = None
        if abs(B) > 1e-6:
            val = -A / B
            if val > 0:
                f2_ortho = val

        f2_equal = None
        if abs(denom) > 1e-6:
            val = (C1 - C2) / denom
            if val > 0:
                f2_equal = val

        # Choose the most consistent positive focal length
        candidates = []
        if f2_ortho is not None:
            candidates.append(np.sqrt(f2_ortho))
        if f2_equal is not None:
            candidates.append(np.sqrt(f2_equal))

        if not candidates:
            logger.warning(
                "Homography constraints yielded no positive focal length; "
                "falling back to f = image_width"
            )
            f_est = max(self.image_width, self.image_height)
        else:
            f_est = float(np.median(candidates))

        # Sanity clamp: focal length should be between 0.5× and 5× image width
        # ( anything outside this range is physically implausible )
        f_min = 0.5 * max(self.image_width, self.image_height)
        f_max = 5.0 * max(self.image_width, self.image_height)
        if not (f_min <= f_est <= f_max):
            logger.warning(
                "Estimated focal length %.1f outside sane range [%.1f, %.1f]; clamping",
                f_est, f_min, f_max,
            )
            f_est = np.clip(f_est, f_min, f_max)

        self._fx = f_est
        self._fy = f_est
        self._cx = cx
        self._cy = cy

        logger.info(
            "CameraParams solved: fx=%.1f, fy=%.1f, cx=%.1f, cy=%.1f "
            "(f2_ortho=%s, f2_equal=%s)",
            self._fx, self._fy, self._cx, self._cy,
            f"{np.sqrt(f2_ortho):.1f}" if f2_ortho else "None",
            f"{np.sqrt(f2_equal):.1f}" if f2_equal else "None",
        )

    # --------------------------------------------------------------------- #
    # Compatibility helpers
    # --------------------------------------------------------------------- #

    def scale_to_resolution(self, new_w: int, new_h: int) -> "CameraParams":
        """Return a *new* CameraParams scaled to a different resolution.

        Useful when the depth map is at ¼ resolution and you need K in
        depth-map pixel units.
        """
        sx = new_w / self.image_width
        sy = new_h / self.image_height
        return CameraParams(
            pixel_points=[(p[0] * sx, p[1] * sy) for p in self._pixel_points],
            world_points=self._world_points,
            image_width=new_w,
            image_height=new_h,
        )
