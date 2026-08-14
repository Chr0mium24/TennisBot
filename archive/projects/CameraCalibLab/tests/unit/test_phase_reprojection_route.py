from __future__ import annotations

from camera_calib_lab.routes.phase_reprojection import (
    PhaseReprojectionRouteConfig,
    PhaseReprojectionSweepConfig,
    run_phase_reprojection_route,
    run_phase_reprojection_sweep,
)


def test_phase_reprojection_route_builds_phase_observation_artifact() -> None:
    config = PhaseReprojectionRouteConfig(
        route_id="unit_phase_route",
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

    strict = run_phase_reprojection_route(config, "phase.mono.reprojection.strict")
    photometric = run_phase_reprojection_route(config, "phase.mono.photometric_candidate_reprojection")

    assert photometric.route_result.accepted is True
    assert len(photometric.phase_observation.views) == 4
    assert photometric.phase_observation.views[0].points[0].selected_candidate == "elliptic:3.5"
    assert photometric.route_result.metrics["roi_center_rms_px"] < strict.route_result.metrics["roi_center_rms_px"]
    assert photometric.route_result.metrics["held_out_validation_rms_px"] < strict.route_result.metrics["held_out_validation_rms_px"]


def test_phase_reprojection_sweep_accepts_photometric_candidate_route() -> None:
    route_config = PhaseReprojectionRouteConfig(
        route_id="unit_phase_sweep_route",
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
    sweep_config = PhaseReprojectionSweepConfig(
        route_id="unit_phase_sweep",
        seed=7,
        repeats=1,
        scenarios=("elliptic_defocus",),
        route_config=route_config,
    )

    sweep = run_phase_reprojection_sweep(
        sweep_config,
        ("phase.mono.reprojection.strict", "phase.mono.photometric_candidate_reprojection"),
    )

    assert sweep["accepted"] is True
    assert sweep["acceptance"]["calibration_rms_ratio"] < 0.1
    assert sweep["summary"]["phase.mono.photometric_candidate_reprojection"]["accepted_runs"] == 1
