from __future__ import annotations

from camera_calib_lab.detection.base import DetectorNotImplemented
from camera_calib_lab.registries.detectors import register_detector

register_detector(
    DetectorNotImplemented(
        id="charuco.opencv",
        name="OpenCV ChArUco detector",
        target_types=("charuco",),
    )
)
