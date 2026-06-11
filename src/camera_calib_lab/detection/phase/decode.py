from __future__ import annotations

from camera_calib_lab.detection.base import DetectorNotImplemented
from camera_calib_lab.registries.detectors import register_detector

register_detector(
    DetectorNotImplemented(
        id="phase.multifrequency_decode",
        name="Multi-frequency phase decoder",
        target_types=("phase_screen",),
    )
)
