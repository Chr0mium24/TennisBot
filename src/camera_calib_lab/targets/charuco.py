from __future__ import annotations

from camera_calib_lab.registries.targets import register_target
from camera_calib_lab.targets.base import StaticTargetPlugin

register_target(
    StaticTargetPlugin(
        id="charuco.board",
        name="ChArUco board",
        target_type="charuco",
        parameters={
            "squares_x": 7,
            "squares_y": 5,
            "square_length_m": 0.04,
            "marker_length_m": 0.03,
            "dictionary": "DICT_4X4_50",
        },
    )
)
