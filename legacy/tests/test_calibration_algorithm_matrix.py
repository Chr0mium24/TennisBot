from __future__ import annotations

import json
from pathlib import Path

from tennisbotcv.calibration.diagnostics import algorithm_matrix as matrix


def test_algorithm_matrix_builds_missing_scorecard_with_required_source_root(tmp_path: Path) -> None:
    session_runs = tmp_path / "session" / "runs"
    baseline_runs = tmp_path / "baseline"
    write_json(
        baseline_runs / "phase_target_assets_smoke_validation" / "result.json",
        {
            "accepted": True,
            "target": {"active_pattern": "fringe_xy"},
            "gate_checks": {},
            "decode": {"method": "phase_decode", "center_rms_px": 0.001},
            "phase_contrast_check": {},
        },
    )

    scorecard = matrix.load_or_build_scorecard(
        tmp_path / "missing_scorecard.json",
        session_runs,
        required_source_roots=[baseline_runs],
    )

    assert any(row["stage"] == "target_asset_gate" for row in scorecard["rows"])
    assert not any(
        item["label"] == "phase_target_assets_smoke_validation"
        for item in scorecard["missing_sources"]
    )


def test_algorithm_matrix_covers_four_route_lanes() -> None:
    report = matrix.build_algorithm_matrix({"created_at": "now", "rows": complete_scorecard_rows()})

    assert report["status"] == "ready"
    assert report["gaps"] == []
    assert report["recommended_actions"] == []
    lanes = {item["route_item"]: item for item in report["matrix"]}
    assert lanes["PSF/ISP simulation upgrade"]["status"] == "ready"
    assert lanes["Compare local/global photometric optimization"]["status"] == "ready"
    assert lanes["Compare defocus active patterns"]["status"] == "ready"
    assert lanes["Combine photometric optimization with phase methods"]["status"] == "ready"
    assert lanes["Compare local/global photometric optimization"]["groups"][0]["name"] == "local_roi"
    assert lanes["Compare local/global photometric optimization"]["best"]["method"] != "oracle_truth_points"
    assert lanes["Combine photometric optimization with phase methods"]["best"]["method"] == (
        "phase_photometric_fringe_candidate_reprojection"
    )


def test_algorithm_matrix_reports_missing_global_photometric_evidence() -> None:
    rows = [
        row(
            "local_active_pattern",
            "phase_circular_grating",
            "defocus=0.00px",
            center_rms_px=0.001,
        ),
        row(
            "local_active_pattern",
            "phase_concentric_multifrequency",
            "defocus=4.00px",
            center_rms_px=0.002,
        ),
        row(
            "local_active_pattern",
            "phase_fringe_xy",
            "defocus=4.00px",
            center_rms_px=0.003,
        ),
        row(
            "local_active_pattern",
            "phase_photometric_fringe_xy",
            "defocus=4.00px",
            center_rms_px=0.0015,
        ),
    ]

    report = matrix.build_algorithm_matrix({"rows": rows})

    assert report["status"] == "partial"
    gaps = {(item["route_item"], item["gap"]) for item in report["gaps"]}
    assert (
        "Compare local/global photometric optimization",
        "missing fullboard photometric rows",
    ) in gaps
    assert (
        "Compare local/global photometric optimization",
        "missing multiview target-reprojection rows",
    ) in gaps
    assert any(
        "Add local/fullboard/multiview photometric evidence" in action
        for action in report["recommended_actions"]
    )


def complete_scorecard_rows() -> list[dict]:
    return [
        row(
            "local_imaging_chain",
            "phase_circular_grating",
            "matched_defocus2",
            center_rms_px=0.001,
        ),
        row(
            "local_imaging_chain",
            "phase_fringe_xy",
            "elliptic_defocus",
            center_rms_px=0.002,
        ),
        row(
            "local_imaging_chain",
            "phase_photometric_fringe_xy",
            "gamma_blacklevel_mismatch",
            center_rms_px=0.0015,
        ),
        row(
            "local_active_pattern",
            "phase_circular_grating",
            "defocus=0.00px",
            center_rms_px=0.0003,
        ),
        row(
            "local_active_pattern",
            "phase_concentric_multifrequency",
            "defocus=4.00px",
            center_rms_px=0.002,
        ),
        row(
            "local_active_pattern",
            "phase_fringe_xy",
            "defocus=4.00px",
            center_rms_px=0.003,
        ),
        row(
            "local_active_pattern",
            "phase_photometric_fringe_xy",
            "defocus=4.00px",
            center_rms_px=0.0015,
        ),
        row(
            "fullboard_candidate",
            "fullboard_photometric",
            "elliptic_defocus",
            center_rms_px=0.005,
            grid_image_rms_px=0.03,
            selected_model="elliptic:5",
        ),
        row(
            "multiview_candidate",
            "oracle_truth_points",
            "elliptic:5",
            calib_rms_px=0.0,
        ),
        row(
            "multiview_candidate",
            "phase_decode_reprojection",
            "elliptic:5",
            calib_rms_px=0.001,
        ),
        row(
            "multiview_candidate",
            "phase_photometric_fringe_candidate_reprojection",
            "elliptic:5",
            calib_rms_px=0.0012,
            selected_counts={"elliptic:5": 96},
        ),
        row(
            "multiview_validation",
            "phase_photometric_fringe_candidate_reprojection",
            "elliptic:5",
            calib_rms_px=0.0013,
            validation_reprojection_rms_px=0.0016,
            selected_counts={"elliptic:5": 144},
        ),
        row(
            "multiview_cross_validation",
            "phase_photometric_fringe_candidate_reprojection",
            "elliptic:5",
            calib_rms_px=0.0014,
            cross_validation_reprojection_rms_px=0.0017,
            selected_counts={"elliptic:5": 144},
        ),
        row(
            "multiview_sweep",
            "phase_photometric_fringe_candidate_reprojection",
            "gamma_blacklevel_mismatch",
            calib_rms_px=0.0009,
            cross_validation_reprojection_rms_px=0.001,
            selected_counts={"gamma_blacklevel:5": 144},
        ),
    ]


def row(stage: str, method: str, scenario: str, **values) -> dict:
    payload = {
        "stage": stage,
        "source": f"{stage}_source",
        "scenario": scenario,
        "method": method,
        "status": "ready",
        "center_rms_px": None,
        "calib_rms_px": None,
        "grid_image_rms_px": None,
        "validation_reprojection_rms_px": None,
        "cross_validation_reprojection_rms_px": None,
        "selected_model": None,
        "selected_counts": None,
    }
    payload.update(values)
    return payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
