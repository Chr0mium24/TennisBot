from __future__ import annotations

import json
from pathlib import Path

from tennisbotcv.calibration.workflows import phase_route_handoff as handoff


def test_missing_route_run_action_uses_session_manifest(tmp_path: Path) -> None:
    session_dir = tmp_path / "session001"
    session_dir.mkdir()
    manifest = tmp_path / "target" / "manifest.json"
    (session_dir / "capture_plan.json").write_text(
        json.dumps({"manifest": str(manifest)}, indent=2),
        encoding="utf-8",
    )

    stage = handoff.route_run_stage(tmp_path / "runs", result=None, session_dir=str(session_dir))

    assert stage["accepted"] is False
    assert "--session-dir" in stage["next_action"]
    assert str(session_dir) in stage["next_action"]
    assert f"--manifest {manifest}" in stage["next_action"]


def test_route_run_stage_reports_planned_and_executed_steps(tmp_path: Path) -> None:
    result = {
        "status": "blocked",
        "completed_steps": 0,
        "executed_steps": 1,
        "planned_steps": 13,
        "steps": [{"name": "session_capture_audit", "returncode": 2}],
    }

    stage = handoff.route_run_stage(tmp_path / "runs", result=result)

    assert stage["summary"]["completed_steps"] == 0
    assert stage["summary"]["executed_steps"] == 1
    assert stage["summary"]["planned_steps"] == 13


def test_operator_actions_include_first_open_closure_command() -> None:
    readiness = {
        "next_actions": ["Run real capture."],
        "closure_plan": [
            {
                "name": "plan_or_prepare_real_capture_session",
                "status": "open",
                "command": "uv run python planner.py",
            },
            {
                "name": "run_real_phase_capture_route",
                "status": "open",
                "command": "uv run python route.py",
            },
        ],
    }
    stages = [
        {
            "name": "route_readiness",
            "accepted": False,
            "next_action": "Follow readiness next_actions.",
        }
    ]

    actions = handoff.operator_actions(stages, readiness)

    assert "Run real capture." in actions
    assert "closure:plan_or_prepare_real_capture_session: uv run python planner.py" in actions
    assert not any("route.py" in action for action in actions)


def test_open_closure_steps_ignores_closed_items() -> None:
    readiness = {
        "closure_plan": [
            {"name": "done", "status": "closed"},
            {"name": "todo", "status": "open"},
        ]
    }

    assert handoff.open_closure_steps(readiness) == [{"name": "todo", "status": "open"}]


def test_operator_actions_include_first_stage_recommendations() -> None:
    stages = [
        {
            "name": "left_real_phase_calibration",
            "accepted": False,
            "next_action": "Rerun mono calibration.",
            "recommended_actions": ["Add more accepted real phase-capture views before mono calibration."],
        }
    ]

    actions = handoff.operator_actions(stages, readiness=None)

    assert actions == [
        "left_real_phase_calibration: Rerun mono calibration.",
        "left_real_phase_calibration: Add more accepted real phase-capture views before mono calibration.",
    ]


def test_batch_gate_recommended_actions_include_view_name() -> None:
    result = {
        "views": [
            {"name": "view001", "accepted": True, "recommended_actions": ["unused"]},
            {
                "name": "view002",
                "accepted": False,
                "recommended_actions": ["Improve focus before recapturing."],
            },
        ]
    }

    assert handoff.batch_gate_recommended_actions(result) == [
        "view002: Improve focus before recapturing."
    ]


def test_package_stage_recommendations_feed_operator_actions(tmp_path: Path) -> None:
    package_path = tmp_path / "package.json"
    package_path.write_text(
        json.dumps(
            {
                "status": "blocked",
                "accepted": False,
                "readiness": {"status": "blocked"},
                "quality": {},
                "stereo": {},
                "failures": ["readiness is not ready: real_capture_sequence_gate"],
                "recommended_actions": ["Resolve readiness blockers before package export."],
            }
        ),
        encoding="utf-8",
    )

    stage = handoff.package_stage(package_path)
    actions = handoff.operator_actions([stage], readiness=None)

    assert stage["recommended_actions"] == ["Resolve readiness blockers before package export."]
    assert actions == [
        "final_calibration_package: Fix package failures or rerun `calibration_cli.py package export`.",
        "final_calibration_package: Resolve readiness blockers before package export.",
    ]


def test_session_audit_stage_recommendations_feed_operator_actions(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    audit_dir = runs_root / "phase_capture_session_audit"
    audit_dir.mkdir(parents=True)
    (audit_dir / "result.json").write_text(
        json.dumps(
            {
                "status": "blocked",
                "accepted": False,
                "paired_ready_count": 0,
                "left": {"ready_views": 0},
                "right": {"ready_views": 0},
                "capture_progress": {
                    "remaining_pairs_needed": 6,
                    "next_view_to_fix": {"name": "view001"},
                },
                "expected_files": ["phase_00.png"],
                "failures": ["paired ready views 0 < min_pairs 6"],
                "warnings": [],
                "recommended_actions": ["Capture both left/view001 and right/view001 with files: phase_00.png."],
            }
        ),
        encoding="utf-8",
    )

    stage = handoff.session_audit_stage(runs_root)
    actions = handoff.operator_actions([stage], readiness=None)

    assert stage["recommended_actions"] == [
        "Capture both left/view001 and right/view001 with files: phase_00.png."
    ]
    assert actions == [
        "session_capture_audit: Fill or replace not-ready left/right view folders, remove extra images, and fix unreadable, wrong-size, or low-dynamic-range frames before batch build.",
        "session_capture_audit: Capture both left/view001 and right/view001 with files: phase_00.png.",
    ]


def test_preflight_stage_recommendations_feed_operator_actions(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    preflight_dir = runs_root / "phase_capture_route_preflight"
    preflight_dir.mkdir(parents=True)
    (preflight_dir / "result.json").write_text(
        json.dumps(
            {
                "status": "blocked",
                "accepted": False,
                "pairs": {"paired_ready_count": 2},
                "left": {"views": [{}, {}, {}]},
                "right": {"views": [{}, {}]},
                "image_size": {"common_shape_px": [1280, 720]},
                "coverage": {},
                "failures": [{"camera": "stereo", "check": "paired_views", "message": "paired_views=2 expected>=3"}],
                "warnings": [],
                "recommended_actions": ["Capture or fix matching right-side views for: view003."],
            }
        ),
        encoding="utf-8",
    )

    stage = handoff.preflight_stage(runs_root)
    actions = handoff.operator_actions([stage], readiness=None)

    assert stage["recommended_actions"] == ["Capture or fix matching right-side views for: view003."]
    assert actions == [
        "paired_capture_preflight: Fix pair-name, frame-count, image-size, or corner geometry failures; heed coverage warnings by adding more varied poses.",
        "paired_capture_preflight: Capture or fix matching right-side views for: view003.",
    ]


def test_batch_build_stage_recommendations_feed_operator_actions(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    build_dir = runs_root / "phase_capture_batch_build"
    build_dir.mkdir(parents=True)
    (build_dir / "result.json").write_text(
        json.dumps(
            {
                "status": "blocked",
                "accepted": False,
                "paired_ready_count": 1,
                "left": {"ready_views": 1, "discovered_views": 2, "rejected_views": 1},
                "right": {"ready_views": 1, "discovered_views": 1, "rejected_views": 0},
                "failures": ["paired ready views 1 < min_pairs 2"],
                "recommended_actions": ["Inspect left/view002/corner_overlay.png and correct image_corners."],
            }
        ),
        encoding="utf-8",
    )

    stage = handoff.batch_build_stage(runs_root)
    actions = handoff.operator_actions([stage], readiness=None)

    assert stage["recommended_actions"] == [
        "Inspect left/view002/corner_overlay.png and correct image_corners."
    ]
    assert actions == [
        "build_capture_batches: Inspect each generated corner_overlay.png, correct bad four-corner proposals, and rerun batch build.",
        "build_capture_batches: Inspect left/view002/corner_overlay.png and correct image_corners.",
    ]


def test_scorecard_stage_recommendations_feed_operator_actions(tmp_path: Path) -> None:
    scorecard_path = tmp_path / "scorecard.json"
    scorecard_path.write_text(
        json.dumps(
            {
                "status": "ready",
                "rows": [],
                "missing_sources": [{"stage": "local_imaging_chain", "label": "imaging_chain_sensitivity"}],
                "route_coverage": [],
                "recommended_actions": ["Generate missing scorecard source local_imaging_chain/imaging_chain_sensitivity."],
            }
        ),
        encoding="utf-8",
    )

    stage = handoff.scorecard_stage(scorecard_path)
    actions = handoff.operator_actions([stage], readiness=None)

    assert stage["recommended_actions"] == [
        "Generate missing scorecard source local_imaging_chain/imaging_chain_sensitivity."
    ]
    assert actions == [
        "route_scorecard: Generate the missing experiment evidence, then rerun scorecard.",
        "route_scorecard: Generate missing scorecard source local_imaging_chain/imaging_chain_sensitivity.",
    ]


def test_algorithm_matrix_stage_recommendations_feed_operator_actions(tmp_path: Path) -> None:
    matrix_path = tmp_path / "matrix.json"
    matrix_path.write_text(
        json.dumps(
            {
                "status": "partial",
                "scorecard_rows": 4,
                "matrix": [{"route_item": "Compare local/global photometric optimization", "status": "partial"}],
                "gaps": [
                    {
                        "route_item": "Compare local/global photometric optimization",
                        "gap": "missing fullboard photometric rows",
                    }
                ],
                "recommended_actions": ["Add local/fullboard/multiview photometric evidence."],
            }
        ),
        encoding="utf-8",
    )

    stage = handoff.algorithm_matrix_stage(matrix_path)
    actions = handoff.operator_actions([stage], readiness=None)

    assert stage["recommended_actions"] == ["Add local/fullboard/multiview photometric evidence."]
    assert actions == [
        "algorithm_route_matrix: Generate the missing algorithm evidence, then rerun scorecard and algorithm matrix.",
        "algorithm_route_matrix: Add local/fullboard/multiview photometric evidence.",
    ]


def test_readiness_stage_recommendations_feed_operator_actions(tmp_path: Path) -> None:
    readiness_path = tmp_path / "readiness.json"
    readiness_path.write_text(
        json.dumps(
            {
                "status": "blocked",
                "blockers": [{"name": "real_capture_sequence_gate", "evidence": "real capture missing"}],
                "warnings": [],
                "limits": {},
                "closure_plan": [],
                "recommended_actions": ["closure:plan_or_prepare_real_capture_session: uv run python planner.py"],
            }
        ),
        encoding="utf-8",
    )

    stage = handoff.readiness_stage(readiness_path)
    actions = handoff.operator_actions([stage], readiness=None)

    assert stage["recommended_actions"] == [
        "closure:plan_or_prepare_real_capture_session: uv run python planner.py"
    ]
    assert actions == [
        "route_readiness: Follow readiness next_actions and rerun route_scorecard plus route_readiness.",
        "route_readiness: closure:plan_or_prepare_real_capture_session: uv run python planner.py",
    ]
