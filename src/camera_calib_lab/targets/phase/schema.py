from __future__ import annotations

from camera_calib_lab.registries.targets import register_target
from camera_calib_lab.targets.base import StaticTargetPlugin

register_target(
    StaticTargetPlugin(
        id="phase.screen",
        name="Active phase screen target",
        target_type="phase_screen",
        parameters={
            "cols": 6,
            "rows": 4,
            "active_pattern": "fringe_xy_multifrequency",
            "phase_steps": 4,
            "frame_hold_ms": 900,
        },
        physical_units="screen_px_or_m_from_ppi",
    )
)
