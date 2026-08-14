from __future__ import annotations

import json
from pathlib import Path

from tennisbotcv.calibration.workflows import phase_capture_batch_builder as builder


def test_batch_builder_loads_session_plan_targets(tmp_path: Path) -> None:
    session_dir = tmp_path / "session001"
    left_root = session_dir / "left"
    right_root = session_dir / "right"
    left_root.mkdir(parents=True)
    right_root.mkdir(parents=True)
    (session_dir / "capture_plan.json").write_text(
        json.dumps(
            {
                "coverage_guidance": {"planned_center_span_norm": [0.4, 0.5]},
                "views": [
                    {
                        "name": "view001",
                        "pose": "center_near",
                        "coverage_role": "large-scale center anchor",
                        "target_center_norm": [0.5, 0.5],
                        "target_area_fraction": 0.22,
                        "target_tolerance": {"center_norm": 0.08, "area_fraction": 0.05},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    session_plan = builder.load_session_plan(left_root, right_root)
    metadata = builder.planned_view_metadata(session_plan, "view001")

    assert session_plan is not None
    assert session_plan["coverage_guidance"]["planned_center_span_norm"] == [0.4, 0.5]
    assert metadata["coverage_role"] == "large-scale center anchor"
    assert metadata["target_center_norm"] == [0.5, 0.5]
    assert metadata["target_area_fraction"] == 0.22


def test_batch_builder_recommends_fixes_for_blocked_views() -> None:
    report = {
        "accepted": False,
        "limits": {"min_views": 2, "min_pairs": 2},
        "paired_ready_count": 1,
        "left": {
            "ready_views": 1,
            "ready_view_names": ["view001", "view002"],
            "views": [
                {
                    "name": "view003",
                    "accepted": False,
                    "reason": "corner proposal did not produce usable image_corners",
                    "preview_failed_checks": ["decode_rms_px"],
                    "preview_recommended_actions": ["Improve focus before recapturing."],
                    "frame_count": 8,
                    "active_area_fraction": 0.01,
                }
            ],
        },
        "right": {
            "ready_views": 1,
            "ready_view_names": ["view001"],
            "views": [],
        },
    }

    actions = builder.batch_build_recommended_actions(report)

    assert "Fix rejected left views or capture more left views until ready_views >= 2." in actions
    assert "Add/fix same-name left/right views until paired_ready_views >= 2." in actions
    assert "Capture or fix matching right-side views for batch build: view002." in actions
    assert any("corner_overlay.png" in action for action in actions)
    assert any("decode_rms_px" in action for action in actions)
    assert "left/view003: Improve focus before recapturing." in actions
    assert any("Move the target closer" in action for action in actions)


def test_batch_builder_keeps_ready_report_quiet() -> None:
    report = {
        "accepted": True,
        "limits": {"min_views": 1, "min_pairs": 1},
        "paired_ready_count": 1,
        "left": {"ready_views": 1, "ready_view_names": ["view001"], "views": []},
        "right": {
            "ready_views": 1,
            "ready_view_names": ["view001"],
            "views": [{"name": "view002", "accepted": False, "reason": "ignored"}],
        },
    }

    assert builder.batch_build_recommended_actions(report) == []
