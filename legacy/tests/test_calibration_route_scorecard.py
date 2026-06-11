from __future__ import annotations

import json
from pathlib import Path

from tennisbotcv.calibration.diagnostics import scorecard


def test_scorecard_discovers_real_capture_mono_and_stereo_results(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    write_json(runs_root / "phase_capture_sequence_real001" / "result.json", real_capture_result())
    write_json(runs_root / "phase_capture_real_calibration_left" / "result.json", real_mono_result())
    write_json(runs_root / "phase_capture_stereo_calibration" / "result.json", real_stereo_result())

    report = scorecard.build_scorecard(runs_root)

    rows = report["rows"]
    assert any(
        row["stage"] == "capture_sequence_gate"
        and row["source"] == "phase_capture_sequence_real001"
        and row["status"] == "ready"
        and "manifest_asset_frames" not in row["scenario"]
        for row in rows
    )
    assert any(
        row["stage"] == "multiview_validation"
        and row["source"] == "phase_capture_real_calibration_left"
        and row["validation_reprojection_rms_px"] == 0.004
        for row in rows
    )
    assert any(
        row["stage"] == "multiview_cross_validation"
        and row["source"] == "phase_capture_real_calibration_left"
        and row["cross_validation_reprojection_rms_px"] == 0.004
        for row in rows
    )
    assert any(
        row["stage"] == "stereo_validation"
        and row["source"] == "phase_capture_stereo_calibration"
        and row["validation_reprojection_rms_px"] == 0.004
        and row["cross_validation_reprojection_rms_px"] == 0.004
        for row in rows
    )
    coverage = {item["route_item"]: item["status"] for item in report["route_coverage"]}
    assert coverage["Remaining validation"] == "covered"
    assert coverage["Real stereo phase validation"] == "covered"
    assert not any("Remaining validation" in action for action in report["recommended_actions"])


def test_scorecard_uses_required_source_root_for_session_runs(tmp_path: Path) -> None:
    session_runs = tmp_path / "session" / "runs"
    baseline_runs = tmp_path / "baseline_runs"
    write_json(
        baseline_runs / "phase_target_assets_smoke_validation" / "result.json",
        real_capture_result(),
    )
    write_json(session_runs / "phase_capture_real_calibration_left" / "result.json", real_mono_result())

    report = scorecard.build_scorecard(session_runs, required_source_roots=[baseline_runs])

    rows = report["rows"]
    assert any(
        row["stage"] == "target_asset_gate"
        and row["source"] == "phase_target_assets_smoke_validation"
        and row["path"].startswith(str(baseline_runs))
        for row in rows
    )
    assert not any(
        item["label"] == "phase_target_assets_smoke_validation"
        for item in report["missing_sources"]
    )
    assert report["required_source_roots"] == [str(session_runs), str(baseline_runs)]


def test_scorecard_recommends_missing_sources_and_real_validation(tmp_path: Path) -> None:
    report = scorecard.build_scorecard(tmp_path / "runs")

    assert report["missing_sources"]
    assert any("Generate missing scorecard source" in action for action in report["recommended_actions"])
    assert any("real mono held-out/CV validation" in action for action in report["recommended_actions"])
    assert any("calibration_cli.py calibrate stereo-phase" in action for action in report["recommended_actions"])


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def real_capture_result() -> dict:
    return {
        "accepted": True,
        "target": {"active_pattern": "fringe_xy"},
        "path_source": "dir:captures/left/view001",
        "gate_checks": {"decode_rms_within_limit": True},
        "decode": {"method": "phase_decode", "center_rms_px": 0.001, "center_p95_px": 0.002},
        "phase_contrast_check": {"median_contrast_ratio": 1.0, "axis_balance_ratio": 1.0},
        "mean_sequence_check": {"mean_residual_rms_gray": 0.5},
    }


def real_mono_result() -> dict:
    return {
        "status": "ready",
        "accepted": True,
        "methods": {
            "real_phase_capture_reprojection": {
                "calibration": {
                    "rms_px": 0.003,
                    "opencv_std_intrinsics": {"fx": 0.01},
                    "stability": {"normalized_condition_number": 10.0},
                },
                "validation": {"reprojection_rms_px": 0.004},
                "cross_validation": {"reprojection_rms_px": 0.004},
            }
        },
    }


def real_stereo_result() -> dict:
    return {
        "status": "ready",
        "accepted": True,
        "methods": {
            "real_phase_stereo_reprojection": {
                "calibration": {"rms_px": 0.003, "baseline": 28.0},
                "validation": {"reprojection_rms_px": 0.004},
                "cross_validation": {"reprojection_rms_px": 0.004},
            }
        },
    }
