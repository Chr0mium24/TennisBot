from __future__ import annotations

from camera_calib_lab.contracts.observations import Point2


def ordered_quad(points: tuple[Point2, Point2, Point2, Point2]) -> tuple[Point2, Point2, Point2, Point2]:
    return points
