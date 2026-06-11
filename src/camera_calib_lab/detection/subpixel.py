from __future__ import annotations

from camera_calib_lab.contracts.observations import Point2


def identity_subpixel(points: tuple[Point2, ...]) -> tuple[Point2, ...]:
    return points
