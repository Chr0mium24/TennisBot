from __future__ import annotations

from camera_calib_lab.routes.phase_reprojection.scorecard import (
    PhaseRouteScorecardConfig,
    build_phase_route_handoff,
    build_phase_route_readiness,
    build_phase_route_scorecard,
)


def test_phase_route_scorecard_accepts_complete_p0_evidence() -> None:
    config = PhaseRouteScorecardConfig(
        max_multiview_validation_rms_px=0.002,
        max_sweep_validation_rms_px=0.002,
        max_fullboard_grid_rms_px=0.5,
    )
    multiview = {
        "phase.mono.photometric_candidate_reprojection": {
            "accepted": True,
            "status": "ready",
            "metrics": {
                "held_out_validation_rms_px": 0.001,
                "calibration_rms_px": 0.001,
            },
        }
    }
    sweep = {
        "accepted": True,
        "status": "ready",
        "acceptance": {"validation_rms_ratio": 0.05},
        "summary": {
            "phase.mono.photometric_candidate_reprojection": {
                "validation_rms_px": 0.001,
                "calibration_rms_px": 0.001,
                "accepted_runs": 2,
                "runs": 2,
            }
        },
    }
    fullboard = {
        "phase.mono.photometric_candidate_reprojection": {
            "accepted": True,
            "status": "ready",
            "metrics": {
                "grid_validation_image_rms_px": 0.25,
                "fullboard_residual_rms": 0.01,
            },
        }
    }

    scorecard = build_phase_route_scorecard("unit_scorecard", multiview, sweep, fullboard, config)
    readiness = build_phase_route_readiness(scorecard)
    handoff = build_phase_route_handoff(scorecard, readiness)

    assert scorecard.accepted is True
    assert scorecard.metrics["route_readiness_score"] == 1.0
    assert readiness.accepted is True
    assert readiness.blockers == ()
    assert handoff.accepted is True
