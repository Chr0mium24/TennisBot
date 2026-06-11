from __future__ import annotations

from camera_calib_lab.routes.phase_reprojection import (
    PhaseFullBoardPhotometricConfig,
    run_phase_fullboard_photometric_route,
)


def test_fullboard_photometric_route_improves_coarse_homography() -> None:
    config = PhaseFullBoardPhotometricConfig(
        route_id="unit_fullboard",
        seed=7,
        image_size=(320, 180),
        board_size_px=(180, 120),
        cols=4,
        rows=3,
        margin_px=18,
        pitch_px=12,
        coarse_corner_noise_px=3.0,
        residual_stride=3,
        optimization_steps_px=(2.0, 0.8, 0.25, 0.1),
        max_grid_validation_image_rms_px=0.8,
    )

    strict = run_phase_fullboard_photometric_route(config, "phase.mono.reprojection.strict")
    photometric = run_phase_fullboard_photometric_route(config, "phase.mono.photometric_candidate_reprojection")

    assert strict.accepted is False
    assert photometric.accepted is True
    assert photometric.selected_candidate == "elliptic:3.5"
    assert photometric.metrics["fullboard_center_rms_px"] < strict.metrics["fullboard_center_rms_px"]
    assert photometric.metrics["fullboard_residual_rms"] < strict.metrics["fullboard_residual_rms"]
    assert photometric.metrics["grid_validation_image_rms_px"] < 0.8
