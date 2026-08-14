"""Calibration target definitions and renderers."""

from tennisbotcv.calibration.targets.phase_schema import (
    ACTIVE_PATTERNS,
    PhaseFrameSpec,
    expected_frame_count,
    frame_specs_for_target,
    phase_axis_groups,
    photometric_frame_policy,
    split_multifrequency_fringe_frames,
)
from tennisbotcv.calibration.targets.phase_render import (
    PhaseCondition,
    PhaseRunConfig,
    apply_defocus,
    render_disk,
    render_phase_circular_grating,
    render_phase_fringe_xy,
)
from tennisbotcv.calibration.targets.phase_assets import (
    decode_centers,
    expected_frames,
    format_optional,
    frame_stats,
    load_manifest,
    optional_ge,
    optional_leq,
    validate_assets,
)
from tennisbotcv.calibration.targets.charuco import (
    CharucoBoardMetadata,
    CharucoBoardSpec,
    charuco_board_pixel_size,
    create_charuco_board,
    generate_charuco_board_image,
    validate_charuco_board_spec,
    write_charuco_board_image,
)

__all__ = [
    "ACTIVE_PATTERNS",
    "CharucoBoardMetadata",
    "CharucoBoardSpec",
    "PhaseCondition",
    "PhaseFrameSpec",
    "PhaseRunConfig",
    "apply_defocus",
    "charuco_board_pixel_size",
    "create_charuco_board",
    "decode_centers",
    "expected_frame_count",
    "expected_frames",
    "format_optional",
    "frame_specs_for_target",
    "frame_stats",
    "generate_charuco_board_image",
    "load_manifest",
    "optional_ge",
    "optional_leq",
    "phase_axis_groups",
    "photometric_frame_policy",
    "render_disk",
    "render_phase_circular_grating",
    "render_phase_fringe_xy",
    "split_multifrequency_fringe_frames",
    "validate_assets",
    "validate_charuco_board_spec",
    "write_charuco_board_image",
]
