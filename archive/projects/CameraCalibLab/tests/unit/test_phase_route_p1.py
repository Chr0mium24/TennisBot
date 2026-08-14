from __future__ import annotations

import numpy as np

from camera_calib_lab.detection.phase.photometric import CandidateImagingModel, apply_candidate_psf
from camera_calib_lab.routes.phase_reprojection import (
    PhaseFullBoardPhotometricConfig,
    PhaseReprojectionRouteConfig,
    PhaseRouteP1Config,
    PhaseRouteScorecardConfig,
    PhaseReprojectionSweepConfig,
    run_phase_route_p1_scorecard,
)


def test_candidate_motion_blur_changes_photometric_prediction() -> None:
    frame = np.zeros((32, 32), dtype=np.float64)
    frame[:, 16] = 1.0

    blurred = apply_candidate_psf(frame, CandidateImagingModel(name="motion", motion_blur_px=7, motion_angle_deg=0))

    assert blurred.shape == frame.shape
    assert not np.allclose(blurred, frame)
    assert float(np.sum(blurred)) > 0.0


def test_phase_route_p1_scorecard_accepts_required_gates() -> None:
    route = PhaseReprojectionRouteConfig(
        route_id="unit_p1",
        seed=7,
        image_size=(640, 360),
        cols=4,
        rows=3,
        view_count=4,
        validation_views=1,
        patch_size_px=48,
        pitch_px=14.0,
        center_jitter_px=5.0,
    )
    fullboard = PhaseFullBoardPhotometricConfig(
        route_id="unit_p1",
        seed=7,
        image_size=(320, 180),
        board_size_px=(180, 120),
        cols=4,
        rows=3,
        margin_px=18,
        pitch_px=12,
        coarse_corner_noise_px=3,
        residual_stride=3,
        optimization_steps_px=(2.0, 0.8, 0.25, 0.1),
        max_grid_validation_image_rms_px=0.8,
    )
    p0 = PhaseRouteScorecardConfig(
        route_id="unit_p1",
        route_config=route,
        sweep_config=PhaseReprojectionSweepConfig(route_id="unit_p1", seed=7, repeats=1, scenarios=("elliptic_defocus",), route_config=route),
        fullboard_config=fullboard,
        max_multiview_validation_rms_px=0.003,
        max_sweep_validation_rms_px=0.003,
        max_fullboard_grid_rms_px=0.8,
    )
    p1 = PhaseRouteP1Config(
        route_id="unit_p1",
        route_config=route,
        fullboard_config=fullboard,
        p0_scorecard_config=p0,
        max_passive_validation_rms_px=0.22,
    )

    result = run_phase_route_p1_scorecard(
        p1,
        ("phase.mono.reprojection.strict", "phase.mono.photometric_candidate_reprojection"),
    )

    assert result["accepted"] is True
    assert result["degradation"]["accepted"] is True
    assert result["corner_report"]["accepted"] is True
    assert result["passive_sensitivity"]["accepted"] is True
