from __future__ import annotations

from pathlib import Path

from tennisbotcv.calibration.workflows import active_phase_capture as planner


def test_view_plan_quantitative_targets_clear_preflight_coverage_floor() -> None:
    views = planner.view_plan(12, manifest_info())
    guidance = planner.coverage_guidance(views)

    assert len(views) == 12
    assert guidance["planned_center_span_norm"][0] >= planner.DEFAULT_MIN_CENTER_SPAN_X
    assert guidance["planned_center_span_norm"][1] >= planner.DEFAULT_MIN_CENTER_SPAN_Y
    assert guidance["planned_area_range_ratio"] >= planner.DEFAULT_MIN_AREA_RANGE_RATIO

    for view in views:
        center = view["target_center_norm"]
        assert len(center) == 2
        assert 0.0 < center[0] < 1.0
        assert 0.0 < center[1] < 1.0
        assert view["target_area_fraction"] > 0.0
        assert view["coverage_role"]


def test_session_summary_and_view_readme_include_coverage_targets(tmp_path: Path) -> None:
    session_dir = tmp_path / "session001"
    config = planner.PhaseSessionPlanConfig(
        manifest=str(tmp_path / "missing_manifest.json"),
        views=3,
    )
    report = planner.build_session_plan(config, session_dir)

    planner.write_session(session_dir, report)

    summary = (session_dir / "README.md").read_text(encoding="utf-8")
    view_readme = (session_dir / "left" / "view001" / "README.md").read_text(encoding="utf-8")

    assert "## Coverage Targets" in summary
    assert "| center x span |" in summary
    assert "target center norm" in view_readme
    assert "target area fraction" in view_readme


def manifest_info() -> dict:
    return {
        "expected_files": "phase_00.png ... phase_07.png",
        "frame_count": 8,
    }
