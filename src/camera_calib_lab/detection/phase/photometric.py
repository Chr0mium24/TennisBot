from __future__ import annotations

from camera_calib_lab.contracts.observations import Point2


def no_refinement(point: Point2) -> Point2:
    return point
