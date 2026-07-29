from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts/vision-runtime.py"


def load_script():
    scripts_dir = str(SCRIPT_PATH.parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    spec = importlib.util.spec_from_file_location("vision_runtime_script", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_capture_task_dry_run_records_before_starting_real_runtime(capsys, tmp_path: Path) -> None:
    script = load_script()

    assert script.main([
        "capture-task",
        "--task-id",
        "42",
        "--capture-duration",
        "3",
        "--session",
        "fixture",
        "--log-root",
        str(tmp_path),
        "--dry-run",
    ]) == 0

    output = capsys.readouterr().out
    capture_index = output.index("scripts/record.py stereo")
    manager_index = output.index("target_manager.launch.py")
    runtime_index = output.index("vision_runtime_node")
    assert capture_index < manager_index < runtime_index
    assert "video_replay:=true" in output
    assert "freeze_chassis_pose:=true" in output
    assert "runtime_log_video:=false" in output
    assert "camera.py controls apply" not in output


def test_capture_task_requires_task_id() -> None:
    script = load_script()

    with pytest.raises(ValueError, match="requires --task-id"):
        script.parse_options(["capture-task"])


def test_capture_task_runtime_uses_recorded_files_and_real_pose(tmp_path: Path) -> None:
    script = load_script()
    options = script.parse_options([
        "capture-task",
        "--task-id",
        "7",
        "--allow-missing-yaw",
        "--fallback-yaw",
        "1.2",
    ])
    left = tmp_path / "left.mkv"
    right = tmp_path / "right.mkv"
    replay = script.capture_task_runtime_options(
        options,
        session_root=tmp_path,
        left_video=left,
        right_video=right,
    )

    assert replay.command == "task"
    assert replay.left_device == str(left)
    assert replay.right_device == str(right)
    assert replay.video_replay is True
    assert replay.freeze_chassis_pose is True
    assert replay.allow_missing_yaw is False
    assert replay.fallback_yaw is None
    assert replay.with_manager is True
    assert replay.record is True
    assert replay.video is False


def test_recording_videos_resolves_session_streams(tmp_path: Path) -> None:
    script = load_script()
    left = tmp_path / "left.mkv"
    right = tmp_path / "right.mkv"
    left.write_bytes(b"left")
    right.write_bytes(b"right")
    (tmp_path / "session.json").write_text(
        json.dumps({"streams": {"cam1": left.name, "cam2": right.name}}),
        encoding="utf-8",
    )

    assert script.recording_videos(tmp_path) == (left, right)
