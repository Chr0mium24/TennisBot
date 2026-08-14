from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence, TypeVar

from camera_calib_lab.contracts.status import json_ready
from camera_calib_lab.registries.targets import register_target
from camera_calib_lab.targets.base import StaticTargetPlugin

ACTIVE_PATTERNS = ("fringe_xy", "fringe_xy_multifrequency")
FRINGE_AXES = ("x", "y")
T = TypeVar("T")


@dataclass(frozen=True)
class PhaseFrameSpec:
    frequency_role: str
    axis: str
    pitch_px: float
    phase_step: int

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def phase_frame_specs(
    active_pattern: str,
    phase_steps: int,
    high_pitch_px: float,
    low_frequency_multiplier: float,
) -> list[PhaseFrameSpec]:
    if active_pattern == "fringe_xy":
        return [
            PhaseFrameSpec(
                frequency_role="single",
                axis=axis,
                pitch_px=float(high_pitch_px),
                phase_step=step,
            )
            for axis in FRINGE_AXES
            for step in range(int(phase_steps))
        ]
    if active_pattern == "fringe_xy_multifrequency":
        low_pitch_px = float(high_pitch_px) * float(low_frequency_multiplier)
        return [
            PhaseFrameSpec(
                frequency_role=role,
                axis=axis,
                pitch_px=float(pitch),
                phase_step=step,
            )
            for role, pitch in (("low", low_pitch_px), ("high", float(high_pitch_px)))
            for axis in FRINGE_AXES
            for step in range(int(phase_steps))
        ]
    raise ValueError(f"unsupported phase pattern: {active_pattern}")


def expected_frame_count(active_pattern: str, phase_steps: int) -> int:
    if active_pattern == "fringe_xy":
        return 2 * int(phase_steps)
    if active_pattern == "fringe_xy_multifrequency":
        return 4 * int(phase_steps)
    raise ValueError(f"unsupported phase pattern: {active_pattern}")


def split_multifrequency_fringe_frames(frames: Sequence[T], phase_steps: int) -> tuple[list[T], list[T]]:
    split = 2 * int(phase_steps)
    if len(frames) < 2 * split:
        return [], []
    return list(frames[:split]), list(frames[split : 2 * split])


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
            "high_pitch_px": 28.0,
            "low_frequency_multiplier": 4.0,
            "board_margin_px": 72.0,
            "frame_hold_ms": 900,
        },
        physical_units="screen_px_or_m_from_ppi",
    )
)
