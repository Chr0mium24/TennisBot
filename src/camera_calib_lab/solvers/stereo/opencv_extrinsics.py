from __future__ import annotations

from camera_calib_lab.registries.solvers import register_solver
from camera_calib_lab.solvers.base import SolverNotImplemented

register_solver(
    SolverNotImplemented(
        id="stereo.opencv_extrinsics",
        name="OpenCV stereo extrinsics solver",
        topology="stereo",
    )
)
