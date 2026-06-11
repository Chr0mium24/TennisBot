from __future__ import annotations

from camera_calib_lab.contracts.target import TargetSpec


def render_phase_frame_plan(spec: TargetSpec) -> list[str]:
    steps = int(spec.parameters.get("phase_steps", 4))
    return [f"phase_{index:02d}.png" for index in range(steps)]
