from __future__ import annotations

from camera_calib_lab.registries.targets import register_target
from camera_calib_lab.targets.base import StaticTargetPlugin

register_target(
    StaticTargetPlugin(
        id="circle_grid.board",
        name="Circle grid",
        target_type="circle_grid",
        parameters={"cols": 11, "rows": 8, "spacing_m": 0.025, "asymmetric": False},
    )
)
