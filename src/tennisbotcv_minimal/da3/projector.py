from __future__ import annotations

import logging

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class Projector:
    """Project a 2-D image pixel (+ monocular depth) back to 3-D world coordinates.

    The projector first solves for the camera extrinsics (rotation R and
    translation t) via ``cv2.solvePnP`` using the 4 ground-plane calibration
    points and the approximate intrinsic matrix ``K`` (from ``CameraParams``).

    Once calibrated, a pixel ``(px, py)`` with measured metric depth ``d`` is
    back-projected as follows:

        1.  ``uv = [px, py, 1]ᵀ``
        2.  ``d_c = K⁻¹ @ uv``  (direction in camera coordinates)
        3.  ``P_c = d * d_c / ||d_c[2]||`` … actually we assume DA3 outputs
            the forward depth ``Z_c`` (distance along optical axis), so
            ``P_c = Z_c * normalize(d_c)`` is incorrect.

    Implementation note
    -------------------
    Depth Anything 3 outputs an **inverse depth** map that, for the metric
    variant, predicts the forward distance ``Z_c`` from the camera centre to
    the scene point along the optical axis.  Therefore we use

        ``P_c = Z_c * d_c / |d_c[2]|``

    which places the point at the correct depth along the z-axis while
    maintaining the x/y ratios from the intrinsics.

    Finally the world point is obtained by applying the inverse extrinsic
    transform:

        ``P_w = Rᵀ @ (P_c - t)``
    """

    def __init__(
        self,
        camera_params,
        court_calibrator,
    ) -> None:
        self.camera_params = camera_params
        self.court_calibrator = court_calibrator
        self._R: np.ndarray | None = None
        self._t: np.ndarray | None = None
        self._camera_pos: np.ndarray | None = None
        self._solve_extrinsics()

    def _solve_extrinsics(self) -> None:
        """Use solvePnP on the 4 ground-plane points to recover R, t."""
        # Build 3-D object points (calibration points are on the court plane Z=0)
        obj_pts = np.array(
            [
                [p[0], p[1], 0.0]
                for p in self.court_calibrator.spec.world_points
            ],
            dtype=np.float32,
        )

        # Corresponding image points
        img_pts = np.array(
            [
                [p[0], p[1]]
                for p in self.court_calibrator.spec.pixel_points
            ],
            dtype=np.float32,
        )

        K = self.camera_params.intrinsics_matrix.astype(np.float64)
        dist_coeffs = np.zeros((4, 1), dtype=np.float64)

        success, rvec, tvec = cv2.solvePnP(
            obj_pts,
            img_pts,
            K,
            dist_coeffs,
            flags=cv2.SOLVEPNP_ITERATIVE,
        )
        if not success:
            logger.warning("solvePnP failed; falling back to ground-plane homography X/Y")
            return

        self._R, _ = cv2.Rodrigues(rvec)
        self._t = tvec.reshape(3)

        # Camera centre in world coords: C = -R^T @ t
        self._camera_pos = -self._R.T @ self._t

        # Sanity-check: camera should be above the court and outside it
        logger.info(
            "Camera pose solved: pos=(%.2f, %.2f, %.2f) m",
            self._camera_pos[0],
            self._camera_pos[1],
            self._camera_pos[2],
        )
        logger.info(
            "  Reprojection errors for calibration points (px): "
            + ", ".join(f"{e:.2f}" for e in self._reprojection_errors(K, obj_pts, img_pts))
        )

    def _reprojection_errors(
        self,
        K: np.ndarray,
        obj_pts: np.ndarray,
        img_pts: np.ndarray,
    ) -> list[float]:
        if self._R is None or self._t is None:
            return []
        proj, _ = cv2.projectPoints(
            obj_pts,
            cv2.Rodrigues(self._R)[0],
            self._t,
            K,
            np.zeros((4, 1)),
        )
        errs = np.linalg.norm(proj.reshape(-1, 2) - img_pts, axis=1)
        return [float(e) for e in errs]

    # --------------------------------------------------------------------- #
    # Public API
    # --------------------------------------------------------------------- #

    def pixel_depth_to_world(
        self,
        px: float,
        py: float,
        depth: float,
    ) -> tuple[float, float, float]:
        """Convert a single pixel + forward depth into (X, Y, Z) world coordinates.

        Parameters
        ----------
        px, py:
            Pixel coordinates in **source-resolution** image space.
        depth:
            Forward depth ``Z_c`` in metres (distance along optical axis).

        Returns
        -------
        (X, Y, Z)  – court world coordinates (metres).
        """
        if self._R is None or self._t is None:
            # Fallback to planar homography when calibration fails
            x_ground, y_ground = self.court_calibrator.pixel_to_world(px, py)
            return x_ground, y_ground, float(depth)

        K = self.camera_params.intrinsics_matrix.astype(np.float64)

        # Back-project to camera coordinates
        uv1 = np.array([px, py, 1.0], dtype=np.float64)
        d_c = np.linalg.solve(K, uv1)  # K_inv @ uv1

        # Scale to the correct forward depth Z_c
        scale = depth / d_c[2]
        P_c = d_c * scale

        # Convert camera coords → world coords
        P_w = self._R.T @ (P_c - self._t)

        return float(P_w[0]), float(P_w[1]), float(P_w[2])

    def pixel_euclidean_depth_to_world(
        self,
        px: float,
        py: float,
        euclidean_depth: float,
    ) -> tuple[float, float, float]:
        """Same as ``pixel_depth_to_world`` but converts Euclidean depth → forward depth.

        DA3 outputs the camera-centre-to-point Euclidean distance ``||P_c||``,
        not the forward component ``Z_c``.  This helper internally computes
        ``Z_c = euclidean_depth * |d_z| / ||d_c||`` and then delegates to
        ``pixel_depth_to_world``.
        """
        if self._R is None or self._t is None:
            x_ground, y_ground = self.court_calibrator.pixel_to_world(px, py)
            return x_ground, y_ground, float(euclidean_depth)

        K = self.camera_params.intrinsics_matrix.astype(np.float64)
        uv1 = np.array([px, py, 1.0], dtype=np.float64)
        d_c = np.linalg.solve(K, uv1)

        norm_dc = float(np.linalg.norm(d_c))
        dc_z = float(d_c[2])
        if abs(dc_z) < 1e-9 or norm_dc < 1e-9:
            logger.warning("Degenerate ray during depth conversion; returning raw depth")
            x_ground, y_ground = self.court_calibrator.pixel_to_world(px, py)
            return x_ground, y_ground, float(euclidean_depth)

        # Convert Euclidean distance to forward depth
        Z_c = euclidean_depth * abs(dc_z) / norm_dc
        return self.pixel_depth_to_world(px, py, Z_c)
