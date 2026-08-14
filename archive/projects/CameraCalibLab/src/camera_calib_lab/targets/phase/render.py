from __future__ import annotations

import math

import numpy as np

from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.targets.phase.schema import phase_frame_specs


def render_phase_frame_plan(spec: TargetSpec) -> list[str]:
    specs = phase_frame_specs(
        active_pattern=str(spec.parameters.get("active_pattern", "fringe_xy_multifrequency")),
        phase_steps=int(spec.parameters.get("phase_steps", 4)),
        high_pitch_px=float(spec.parameters.get("high_pitch_px", spec.parameters.get("ring_pitch_px", 28.0))),
        low_frequency_multiplier=float(spec.parameters.get("low_frequency_multiplier", 4.0)),
    )
    return [f"phase_{index:02d}.png" for index, _spec in enumerate(specs)]


def phase_control_centers(spec: TargetSpec, image_size: tuple[int, int]) -> np.ndarray:
    params = spec.parameters
    cols = int(params.get("cols", 6))
    rows = int(params.get("rows", 4))
    margin = float(params.get("board_margin_px", 72.0))
    width, height = image_size
    if cols < 2 or rows < 2:
        raise ValueError("phase target requires at least 2 columns and 2 rows")
    x_values = np.linspace(margin, float(width) - margin, cols)
    y_values = np.linspace(margin, float(height) - margin, rows)
    return np.asarray([(float(x), float(y)) for y in y_values for x in x_values], dtype=np.float64)


def render_phase_frames(spec: TargetSpec, image_size: tuple[int, int]) -> tuple[list[np.ndarray], list[dict[str, object]]]:
    params = spec.parameters
    phase_steps = int(params.get("phase_steps", 4))
    frame_specs = phase_frame_specs(
        active_pattern=str(params.get("active_pattern", "fringe_xy_multifrequency")),
        phase_steps=phase_steps,
        high_pitch_px=float(params.get("high_pitch_px", params.get("ring_pitch_px", 28.0))),
        low_frequency_multiplier=float(params.get("low_frequency_multiplier", 4.0)),
    )
    width, height = image_size
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)
    frames: list[np.ndarray] = []
    records: list[dict[str, object]] = []
    for index, frame_spec in enumerate(frame_specs):
        coord = xx if frame_spec.axis == "x" else yy
        phase = 2.0 * math.pi * frame_spec.phase_step / phase_steps
        image = 0.5 + 0.45 * np.cos((2.0 * math.pi / frame_spec.pitch_px) * coord + phase)
        frame = np.clip(np.round(image * 255.0), 0, 255).astype(np.uint8)
        frames.append(frame)
        records.append(
            {
                "index": index,
                "path": f"frames/phase_{index:02d}.png",
                **frame_spec.to_json_dict(),
                "min_intensity": int(np.min(frame)),
                "mean_intensity": float(np.mean(frame)),
                "max_intensity": int(np.max(frame)),
            }
        )
    return frames, records
