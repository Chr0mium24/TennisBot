from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence, TypeVar

from tennisbotcv.calibration.models import json_ready


ACTIVE_PATTERNS = ("circular", "fringe_xy", "fringe_xy_multifrequency")
FRINGE_AXES = ("x", "y")
MULTIFREQUENCY_ROLES = ("low", "high")

T = TypeVar("T")


@dataclass(frozen=True)
class PhaseFrameSpec:
    frequency_role: str
    axis: str
    pitch_px: float
    phase_step: int

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "frequency_role": self.frequency_role,
            "axis": self.axis,
            "pitch_px": float(self.pitch_px),
            "phase_step": int(self.phase_step),
        }


@dataclass(frozen=True)
class PhasePhysicalSizeSpec:
    width_mm: float
    height_mm: float
    screen_ppi: float

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseTargetSpec:
    active_pattern: str
    cols: int
    rows: int
    control_points: int
    texture_width_px: int
    texture_height_px: int
    board_spacing_px: float
    board_margin_px: float
    ring_pitch_px: float
    high_ring_pitch_px: float
    low_frequency_multiplier: float
    low_ring_pitch_px: float
    phase_steps: int
    physical_size_from_ppi: PhasePhysicalSizeSpec | None = None

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseDisplaySpec:
    frame_hold_ms: int
    html: str
    notes: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseGeometrySpec:
    centers_px: list[list[float]]
    corners_px: list[list[float]]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseTargetManifest:
    created_at: str
    status: str
    target: PhaseTargetSpec
    display: PhaseDisplaySpec
    geometry: PhaseGeometrySpec
    frames: list[dict[str, Any]]
    run_config: dict[str, Any]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def phase_steps_from_target(target: dict[str, Any]) -> int:
    return int(target.get("phase_steps", 0))


def high_pitch_from_target(target: dict[str, Any]) -> float:
    return float(target.get("high_ring_pitch_px", target.get("ring_pitch_px", 1.0)))


def low_pitch_from_target(target: dict[str, Any]) -> float:
    high_pitch = high_pitch_from_target(target)
    multiplier = float(target.get("low_frequency_multiplier", 4.0))
    return float(target.get("low_ring_pitch_px", high_pitch * multiplier))


def low_frequency_multiplier_from_target(target: dict[str, Any]) -> float:
    high_pitch = high_pitch_from_target(target)
    return float(low_pitch_from_target(target) / max(high_pitch, 1e-9))


def expected_frame_count(target_or_pattern: dict[str, Any] | str, phase_steps: int | None = None) -> int | None:
    if isinstance(target_or_pattern, dict):
        active_pattern = str(target_or_pattern.get("active_pattern", ""))
        phase_steps = phase_steps_from_target(target_or_pattern) if phase_steps is None else phase_steps
    else:
        active_pattern = str(target_or_pattern)
        if phase_steps is None:
            raise ValueError("phase_steps is required when target_or_pattern is a string.")
    if active_pattern == "circular":
        return int(phase_steps)
    if active_pattern == "fringe_xy":
        return 2 * int(phase_steps)
    if active_pattern == "fringe_xy_multifrequency":
        return 4 * int(phase_steps)
    return None


def frame_specs_for_target(
    active_pattern: str,
    phase_steps: int,
    high_pitch_px: float,
    lowfreq_multiplier: float,
) -> list[dict[str, Any]]:
    return [
        spec.to_json_dict()
        for spec in phase_frame_specs(
            active_pattern=active_pattern,
            phase_steps=phase_steps,
            high_pitch_px=high_pitch_px,
            lowfreq_multiplier=lowfreq_multiplier,
        )
    ]


def phase_frame_specs(
    active_pattern: str,
    phase_steps: int,
    high_pitch_px: float,
    lowfreq_multiplier: float,
) -> list[PhaseFrameSpec]:
    if active_pattern == "circular":
        return [
            PhaseFrameSpec(
                frequency_role="single",
                axis="radial",
                pitch_px=float(high_pitch_px),
                phase_step=step,
            )
            for step in range(phase_steps)
        ]
    if active_pattern == "fringe_xy":
        return [
            PhaseFrameSpec(
                frequency_role="single",
                axis=axis,
                pitch_px=float(high_pitch_px),
                phase_step=step,
            )
            for axis in FRINGE_AXES
            for step in range(phase_steps)
        ]
    if active_pattern == "fringe_xy_multifrequency":
        low_pitch_px = float(high_pitch_px * lowfreq_multiplier)
        return [
            PhaseFrameSpec(
                frequency_role=role,
                axis=axis,
                pitch_px=float(pitch),
                phase_step=step,
            )
            for role, pitch in (("low", low_pitch_px), ("high", float(high_pitch_px)))
            for axis in FRINGE_AXES
            for step in range(phase_steps)
        ]
    raise ValueError(active_pattern)


def phase_axis_groups(
    frames: Sequence[T],
    active_pattern: str,
    phase_steps: int,
    min_phase_steps: int = 3,
) -> dict[str, list[T]]:
    if phase_steps < min_phase_steps:
        return {}
    if active_pattern == "circular" and len(frames) >= phase_steps:
        return {"radial": list(frames[:phase_steps])}
    if active_pattern == "fringe_xy" and len(frames) >= 2 * phase_steps:
        return {
            "x": list(frames[:phase_steps]),
            "y": list(frames[phase_steps : 2 * phase_steps]),
        }
    if active_pattern == "fringe_xy_multifrequency" and len(frames) >= 4 * phase_steps:
        return {
            "low_x": list(frames[:phase_steps]),
            "low_y": list(frames[phase_steps : 2 * phase_steps]),
            "high_x": list(frames[2 * phase_steps : 3 * phase_steps]),
            "high_y": list(frames[3 * phase_steps : 4 * phase_steps]),
        }
    return {}


def split_multifrequency_fringe_frames(
    frames: Sequence[T],
    phase_steps: int,
) -> tuple[list[T], list[T]]:
    split = 2 * int(phase_steps)
    if len(frames) < 2 * split:
        return [], []
    return list(frames[:split]), list(frames[split : 2 * split])


def photometric_frame_indices(active_pattern: str, phase_steps: int) -> list[int] | None:
    count = expected_frame_count(active_pattern, phase_steps)
    if count is None:
        return None
    if active_pattern == "fringe_xy_multifrequency":
        split = 2 * int(phase_steps)
        return list(range(split, 2 * split))
    return list(range(count))


def photometric_frame_policy(active_pattern: str, phase_steps: int) -> dict[str, Any]:
    indices = photometric_frame_indices(active_pattern, phase_steps)
    if active_pattern == "fringe_xy_multifrequency":
        return {
            "photometric_residual_frames": "high_frequency_only",
            "frame_indices": indices,
            "reason": "low-frequency frames are reserved for phase unwrapping and grid checks; high-frequency frames drive final precision",
        }
    return {
        "photometric_residual_frames": "all_frames",
        "frame_indices": indices,
        "reason": "single-frequency pattern",
    }
