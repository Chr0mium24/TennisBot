from __future__ import annotations

import json
from pathlib import Path

from tennisbotcv.calibration.diagnostics import readiness


def test_capture_gate_rejects_manifest_asset_self_test_by_default(tmp_path: Path) -> None:
    capture_result = write_capture_result(tmp_path / "capture.json", "manifest_asset_frames")
    scorecard = scorecard_with_rows(
        [{"stage": "capture_sequence_gate", "status": "ready", "path": str(capture_result)}]
    )

    gate = readiness.capture_gate(scorecard, allow_self_test_capture=False)
    relaxed = readiness.capture_gate(scorecard, allow_self_test_capture=True)

    assert gate["status"] == "fail"
    assert gate["name"] == "real_capture_sequence_gate"
    assert "self-test" in gate["evidence"]
    assert relaxed["status"] == "pass"


def test_capture_gate_prefers_real_capture_over_self_test(tmp_path: Path) -> None:
    self_test = write_capture_result(tmp_path / "self_test.json", "manifest_asset_frames")
    real_capture = write_capture_result(tmp_path / "real_capture.json", "dir:captures/left/view001")
    scorecard = scorecard_with_rows(
        [
            {"stage": "capture_sequence_gate", "status": "ready", "path": str(self_test)},
            {"stage": "capture_sequence_gate", "status": "ready", "path": str(real_capture)},
        ]
    )

    gate = readiness.capture_gate(scorecard, allow_self_test_capture=False)

    assert gate["status"] == "pass"
    assert gate["details"]["path_source"] == "dir:captures/left/view001"


def test_real_validation_gates_ignore_non_real_phase_rows() -> None:
    scorecard = scorecard_with_rows(
        [
            {
                "stage": "multiview_validation",
                "status": "ready",
                "source": "synthetic_phase_grid_reprojection",
                "validation_reprojection_rms_px": 0.0,
            },
            {
                "stage": "multiview_cross_validation",
                "status": "ready",
                "source": "synthetic_phase_grid_reprojection",
                "cross_validation_reprojection_rms_px": 0.0,
            },
        ]
    )

    validation = readiness.validation_gate(scorecard, max_validation_rms_px=0.005)
    cross_validation = readiness.cross_validation_gate(scorecard, max_cv_rms_px=0.005)

    assert validation["status"] == "fail"
    assert validation["name"] == "real_heldout_validation_gate"
    assert cross_validation["status"] == "fail"
    assert cross_validation["name"] == "real_cross_validation_gate"


def test_real_validation_and_stereo_gates_accept_good_real_rows() -> None:
    scorecard = scorecard_with_rows(
        [
            {
                "stage": "multiview_validation",
                "status": "ready",
                "source": "phase_capture_real_calibration_left/result.json",
                "validation_reprojection_rms_px": 0.004,
            },
            {
                "stage": "multiview_cross_validation",
                "status": "ready",
                "source": "phase_capture_real_calibration_left/result.json",
                "cross_validation_reprojection_rms_px": 0.004,
            },
            {
                "stage": "stereo_validation",
                "status": "ready",
                "source": "phase_capture_stereo_calibration/result.json",
                "validation_reprojection_rms_px": 0.004,
                "cross_validation_reprojection_rms_px": 0.004,
            },
        ]
    )

    assert readiness.validation_gate(scorecard, max_validation_rms_px=0.005)["status"] == "pass"
    assert readiness.cross_validation_gate(scorecard, max_cv_rms_px=0.005)["status"] == "pass"
    assert readiness.stereo_validation_gate(scorecard, max_stereo_rms_px=0.005)["status"] == "pass"


def test_closure_plan_maps_open_real_gates_to_route_commands(tmp_path: Path) -> None:
    gates = [
        readiness.gate(
            "coverage_Remaining_validation",
            "fail",
            "blocker",
            "real camera capture and final validation remain open",
        ),
        readiness.gate(
            "coverage_Real_stereo_phase_validation",
            "fail",
            "blocker",
            "paired left/right real phase validation remains open",
        ),
        readiness.gate(
            "real_capture_sequence_gate",
            "fail",
            "blocker",
            "capture gate only used manifest asset self-test",
        ),
        readiness.gate(
            "real_heldout_validation_gate",
            "fail",
            "blocker",
            "no ready real held-out validation row",
        ),
        readiness.gate(
            "real_cross_validation_gate",
            "fail",
            "blocker",
            "no ready real cross-validation row",
        ),
        readiness.gate(
            "real_stereo_validation_gate",
            "fail",
            "blocker",
            "no ready real stereo validation row",
        ),
    ]

    plan = readiness.closure_plan(
        runs_root=tmp_path / "runs",
        scorecard_path=tmp_path / "runs" / "route_scorecard" / "scorecard.json",
        scorecard=None,
        gates=gates,
        max_validation_rms_px=0.005,
        max_cv_rms_px=0.005,
        max_stereo_rms_px=0.005,
        session_dir=tmp_path / "captures" / "phase_sessions" / "session001",
    )

    items = {item["name"]: item for item in plan}
    route_runs_root = tmp_path / "captures" / "phase_sessions" / "session001" / "runs"
    assert items["plan_or_prepare_real_capture_session"]["status"] == "open"
    assert "calibration_cli.py capture plan-session" in items["plan_or_prepare_real_capture_session"]["command"]
    assert items["run_real_phase_capture_route"]["status"] == "open"
    assert "calibration_cli.py route run" in items["run_real_phase_capture_route"]["command"]
    assert "real_stereo_validation_gate" in items["run_real_phase_capture_route"]["closes"]
    assert str(route_runs_root / "phase_capture_stereo_calibration" / "result.json") in items[
        "run_real_phase_capture_route"
    ]["required_artifacts"]
    assert str(route_runs_root / "route_scorecard" / "scorecard.json") in items[
        "refresh_scorecard_and_readiness"
    ]["required_artifacts"]
    assert str(route_runs_root / "phase_calibration_package" / "package.json") in items[
        "export_final_calibration_package"
    ]["required_artifacts"]


def test_readiness_uses_required_source_root_for_baseline_gates(tmp_path: Path) -> None:
    session_runs = tmp_path / "session" / "runs"
    baseline_runs = tmp_path / "baseline_runs"
    scorecard_path = session_runs / "route_scorecard" / "scorecard.json"
    write_json(
        scorecard_path,
        {
            "missing_sources": [],
            "route_coverage": [],
            "rows": [{"stage": "target_asset_gate", "status": "ready", "source": "asset"}],
        },
    )
    write_json(
        baseline_runs / "phase_capture_degradation_gate_sweep" / "result.json",
        degraded_capture_sweep_result(),
    )
    write_json(
        baseline_runs / "phase_reprojection_validation_sweep" / "result.json",
        {"acceptance": {"accepted": True}},
    )
    write_json(
        baseline_runs / "phase_reprojection_motion_strength_sweep" / "result.json",
        {"acceptance": {"accepted": True}},
    )

    report = readiness.build_readiness_report(
        runs_root=session_runs,
        scorecard_path=scorecard_path,
        allow_self_test_capture=False,
        max_validation_rms_px=0.005,
        max_cv_rms_px=0.005,
        max_stereo_rms_px=0.005,
        required_source_roots=[baseline_runs],
    )
    gates = {item["name"]: item for item in report["gates"]}

    assert report["required_source_roots"] == [str(session_runs), str(baseline_runs)]
    assert gates["capture_degradation_rejection_gate"]["status"] == "pass"
    assert gates["motion_blur_rejection_policy"]["status"] == "pass"
    assert gates["multi_scenario_sweep_gate"]["status"] == "pass"
    assert gates["motion_strength_sweep_gate"]["status"] == "pass"
    assert gates["capture_degradation_rejection_gate"]["details"]["created_at"] == "baseline"


def test_closure_refresh_command_keeps_required_source_root(tmp_path: Path) -> None:
    runs_root = tmp_path / "session" / "runs"
    baseline_runs = tmp_path / "baseline_runs"
    gates = [
        readiness.gate("coverage_Remaining_validation", "fail", "blocker", "real validation open"),
        readiness.gate("coverage_Real_stereo_phase_validation", "fail", "blocker", "stereo validation open"),
    ]

    plan = readiness.closure_plan(
        runs_root=runs_root,
        scorecard_path=runs_root / "route_scorecard" / "scorecard.json",
        scorecard=None,
        gates=gates,
        max_validation_rms_px=0.005,
        max_cv_rms_px=0.005,
        max_stereo_rms_px=0.005,
        required_source_roots=[runs_root, baseline_runs],
        session_dir=tmp_path / "session",
    )

    refresh = {item["name"]: item for item in plan}["refresh_scorecard_and_readiness"]
    command = refresh["command"]

    assert "calibration_cli.py route scorecard" in command
    assert "calibration_cli.py route algorithm-matrix --runs-root" in command
    assert "calibration_cli.py route readiness" in command
    assert f"--runs-root {runs_root}" in command
    assert command.count(f"--required-source-root {baseline_runs}") == 3


def test_closure_plan_marks_prepared_session_step_closed(tmp_path: Path) -> None:
    session_dir = tmp_path / "captures" / "phase_sessions" / "session001"
    write_capture_plan(session_dir, ["view001", "view002"])
    gates = [
        readiness.gate(
            "real_capture_sequence_gate",
            "fail",
            "blocker",
            "real capture missing",
        )
    ]

    plan = readiness.closure_plan(
        runs_root=tmp_path / "runs",
        scorecard_path=tmp_path / "runs" / "route_scorecard" / "scorecard.json",
        scorecard=None,
        gates=gates,
        max_validation_rms_px=0.005,
        max_cv_rms_px=0.005,
        max_stereo_rms_px=0.005,
        session_dir=session_dir,
    )

    items = {item["name"]: item for item in plan}
    assert items["plan_or_prepare_real_capture_session"]["status"] == "closed"
    assert "capture session prepared" in items["plan_or_prepare_real_capture_session"]["evidence"]
    assert items["run_real_phase_capture_route"]["status"] == "open"


def test_capture_session_prepared_requires_all_planned_view_dirs(tmp_path: Path) -> None:
    session_dir = tmp_path / "captures" / "phase_sessions" / "session001"
    write_capture_plan(session_dir, ["view001", "view002"])
    (session_dir / "right" / "view002").rmdir()

    assert readiness.capture_session_prepared(session_dir) is False


def test_closure_plan_closes_after_all_real_gates_pass(tmp_path: Path) -> None:
    gates = [
        readiness.gate("coverage_Remaining_validation", "pass", "blocker", "covered"),
        readiness.gate("coverage_Real_stereo_phase_validation", "pass", "blocker", "covered"),
        readiness.gate("real_capture_sequence_gate", "pass", "blocker", "real capture accepted"),
        readiness.gate("real_heldout_validation_gate", "pass", "blocker", "held-out RMS below limit"),
        readiness.gate("real_cross_validation_gate", "pass", "blocker", "CV RMS below limit"),
        readiness.gate("real_stereo_validation_gate", "pass", "blocker", "stereo RMS below limit"),
        readiness.gate("scorecard_sources_complete", "pass", "blocker", "scorecard ready"),
    ]

    plan = readiness.closure_plan(
        runs_root=tmp_path / "runs",
        scorecard_path=tmp_path / "runs" / "route_scorecard" / "scorecard.json",
        scorecard=None,
        gates=gates,
        max_validation_rms_px=0.005,
        max_cv_rms_px=0.005,
        max_stereo_rms_px=0.005,
    )

    assert {item["name"]: item["status"] for item in plan} == {
        "plan_or_prepare_real_capture_session": "closed",
        "run_real_phase_capture_route": "closed",
        "refresh_scorecard_and_readiness": "closed",
        "export_final_calibration_package": "closed",
    }


def test_closure_plan_uses_manifest_path_from_target_asset_gate(tmp_path: Path) -> None:
    asset_result = tmp_path / "asset_gate" / "result.json"
    manifest = tmp_path / "target" / "manifest.json"
    write_json(asset_result, {"manifest_path": str(manifest)})
    scorecard = scorecard_with_rows(
        [
            {
                "stage": "target_asset_gate",
                "status": "ready",
                "path": str(asset_result),
            }
        ]
    )

    plan = readiness.closure_plan(
        runs_root=tmp_path / "runs",
        scorecard_path=tmp_path / "runs" / "route_scorecard" / "scorecard.json",
        scorecard=scorecard,
        gates=[
            readiness.gate(
                "real_capture_sequence_gate",
                "fail",
                "blocker",
                "real capture missing",
            )
        ],
        max_validation_rms_px=0.005,
        max_cv_rms_px=0.005,
        max_stereo_rms_px=0.005,
    )

    assert f"--manifest {manifest}" in plan[0]["command"]
    assert f"--manifest {manifest}" in plan[1]["command"]


def test_readiness_recommended_actions_include_first_open_closure_step() -> None:
    actions = readiness.readiness_recommended_actions(
        ["Run real capture."],
        [
            {"name": "done", "status": "closed", "command": "closed command"},
            {"name": "todo", "status": "open", "command": "uv run python todo.py"},
            {"name": "later", "status": "open", "command": "uv run python later.py"},
        ],
    )

    assert actions == [
        "Run real capture.",
        "closure:todo: uv run python todo.py",
    ]


def scorecard_with_rows(rows: list[dict]) -> dict:
    return {"rows": rows}


def write_capture_result(path: Path, path_source: str) -> Path:
    path.write_text(
        json.dumps(
            {
                "path_source": path_source,
                "phase_contrast_check": {
                    "median_contrast_ratio": 1.0,
                    "axis_balance_ratio": 1.0,
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def write_capture_plan(session_dir: Path, view_names: list[str]) -> None:
    views = []
    for name in view_names:
        left_dir = session_dir / "left" / name
        right_dir = session_dir / "right" / name
        left_dir.mkdir(parents=True, exist_ok=True)
        right_dir.mkdir(parents=True, exist_ok=True)
        views.append({"name": name, "left_dir": f"left/{name}", "right_dir": f"right/{name}"})
    write_json(session_dir / "capture_plan.json", {"views": views})


def degraded_capture_sweep_result() -> dict:
    required_motion = [
        "motion_x_5",
        "motion_y_5",
        "motion_x_8",
        "motion_y_8",
        "motion_x_12",
        "motion_y_12",
        "motion_x_31",
        "motion_y_31",
    ]
    return {
        "accepted": True,
        "created_at": "baseline",
        "scenarios": [
            {
                "name": name,
                "expected_accepted": False,
                "observed_accepted": False,
                "matched_expectation": True,
            }
            for name in required_motion
        ],
    }
