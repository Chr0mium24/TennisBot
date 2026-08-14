from __future__ import annotations

from pathlib import Path

from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.targets.phase.render import render_phase_frame_plan


def planned_phase_asset_paths(spec: TargetSpec, output_dir: Path) -> list[Path]:
    return [output_dir / name for name in render_phase_frame_plan(spec)]
