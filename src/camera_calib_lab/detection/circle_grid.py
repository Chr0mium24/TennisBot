from __future__ import annotations

from camera_calib_lab.detection.base import DetectorNotImplemented
from camera_calib_lab.registries.detectors import register_detector

register_detector(
    DetectorNotImplemented(
        id="circle_grid.opencv",
        name="OpenCV circle-grid detector",
        target_types=("circle_grid",),
    )
)
