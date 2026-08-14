from __future__ import annotations

import argparse
from pathlib import Path
import sys

from tennisbotcv.calibration.workflows import phase_route_runner as runner
from tennisbotcv.calibration.workflows import phase_route_fixture as fixture


def test_session_route_steps_cover_full_order_and_final_verification(tmp_path: Path) -> None:
    args = runner.apply_session_dir_defaults(default_args(session_dir=str(tmp_path / "session")))
    runs_root = Path(args.runs_root)
    left_batch = runner.effective_left_batch_manifest(args)
    right_batch = runner.effective_right_batch_manifest(args)

    steps = runner.route_steps(args, runs_root, left_batch, right_batch)

    assert [step.name for step in steps] == [
        "session_capture_audit",
        "build_capture_batches",
        "paired_capture_preflight",
        "left_capture_batch_gate",
        "right_capture_batch_gate",
        "left_real_phase_calibration",
        "right_real_phase_calibration",
        "real_phase_stereo_calibration",
        "route_scorecard",
        "algorithm_route_matrix",
        "route_readiness",
        "final_calibration_package",
        "final_package_verification",
    ]
    assert str(tmp_path / "session" / "runs") == str(runs_root)
    assert left_batch == str(tmp_path / "session" / "left" / "phase_capture_batch.json")
    assert right_batch == str(tmp_path / "session" / "right" / "phase_capture_batch.json")
    assert "--session-dir" in steps[0].command
    assert "--left-batch-output" in steps[1].command
    assert "--required-source-root" in steps[8].command
    assert runner.DEFAULT_RUNS_ROOT in steps[8].command
    assert "calibration_cli.py" in steps[9].command[1]
    assert steps[9].command[2:4] == ["route", "algorithm-matrix"]
    assert "--required-source-root" in steps[9].command
    assert runner.DEFAULT_RUNS_ROOT in steps[9].command
    assert "--required-source-root" in steps[10].command
    assert runner.DEFAULT_RUNS_ROOT in steps[10].command
    assert "--package-dir" in steps[-1].command


def test_route_fixture_defaults_to_session_dir_command(tmp_path: Path) -> None:
    command = fixture.route_runner_command(
        runs_root=tmp_path / "runs",
        manifest_path=tmp_path / "manifest.json",
        captures_root=tmp_path / "captures",
        left_batch=tmp_path / "captures" / "left" / "phase_capture_batch.json",
        right_batch=tmp_path / "captures" / "right" / "phase_capture_batch.json",
        batch_route=False,
    )
    batch_command = fixture.route_runner_command(
        runs_root=tmp_path / "runs",
        manifest_path=tmp_path / "manifest.json",
        captures_root=tmp_path / "captures",
        left_batch=tmp_path / "captures" / "left" / "phase_capture_batch.json",
        right_batch=tmp_path / "captures" / "right" / "phase_capture_batch.json",
        batch_route=True,
    )

    assert "--session-dir" in command
    assert str(tmp_path / "captures") in command
    assert "--left-batch-manifest" not in command
    assert "--right-batch-manifest" not in command
    assert "--session-dir" not in batch_command
    assert "--left-batch-manifest" in batch_command
    assert "--right-batch-manifest" in batch_command


def test_run_steps_keeps_planned_count_after_first_failure() -> None:
    steps = [
        runner.RouteStep("first", [sys.executable, "-c", "import sys; sys.exit(2)"]),
        runner.RouteStep("second", [sys.executable, "-c", "import sys; sys.exit(0)"]),
    ]

    report = runner.run_steps(steps)

    assert report["status"] == "blocked"
    assert report["completed_steps"] == 0
    assert report["executed_steps"] == 1
    assert report["planned_steps"] == 2
    assert [step["name"] for step in report["steps"]] == ["first"]


def default_args(session_dir: str = "") -> argparse.Namespace:
    return argparse.Namespace(
        runs_root=runner.DEFAULT_RUNS_ROOT,
        session_dir=session_dir,
        manifest="target_manifest.json",
        left_batch_manifest=runner.DEFAULT_LEFT_BATCH_MANIFEST,
        right_batch_manifest=runner.DEFAULT_RIGHT_BATCH_MANIFEST,
        build_batches=False,
        left_root=runner.DEFAULT_LEFT_ROOT,
        right_root=runner.DEFAULT_RIGHT_ROOT,
        view_glob="view*",
        min_views=6,
        validation_views=2,
        mono_cv_folds=3,
        min_pairs=6,
        min_session_frame_dynamic_range=16.0,
        max_session_sequence_mean_residual=6.0,
        min_session_sequence_mean_correlation=0.75,
        min_center_span_x=0.12,
        min_center_span_y=0.10,
        min_area_range_ratio=1.15,
        allow_weak_coverage=False,
        stereo_validation_pairs=2,
        stereo_cv_folds=3,
        max_validation_rms=0.005,
        max_cv_rms=0.005,
        max_stereo_rms=0.005,
        skip_preflight=False,
        preflight_only=False,
        allow_blocked_readiness=False,
        allow_failed_route=False,
        skip_handoff=False,
        dry_run=False,
    )
