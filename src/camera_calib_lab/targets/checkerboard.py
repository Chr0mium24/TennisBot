from __future__ import annotations

from camera_calib_lab.registries.targets import register_target
from camera_calib_lab.targets.base import StaticTargetPlugin

register_target(
    StaticTargetPlugin(
        id="checkerboard.board",
        name="Classic checkerboard",
        target_type="checkerboard",
        parameters={"cols": 9, "rows": 6, "square_length_m": 0.025},
    )
)
