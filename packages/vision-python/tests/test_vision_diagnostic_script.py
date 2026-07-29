from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts/vision-diagnostic.py"


def load_script():
    scripts_dir = str(SCRIPT_PATH.parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    spec = importlib.util.spec_from_file_location("vision_diagnostic_script", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dry_run_starts_with_capture_and_does_not_publish_targets(capsys, tmp_path: Path) -> None:
    script = load_script()

    assert script.main([
        "capture-analyze",
        "--duration",
        "3",
        "--session",
        "fixture",
        "--output-root",
        str(tmp_path),
        "--dry-run",
    ]) == 0

    output = capsys.readouterr().out
    assert '"real_time_closed_loop": false' in output
    assert "scripts/record.py stereo --duration 3" in output
    assert "scripts/test.py replay stereo" in output
    assert "/target/raw" not in output
    assert "target_manager" not in output


def test_analysis_processes_every_frame_and_records_diagnostics(tmp_path: Path) -> None:
    script = load_script()
    args = script.build_parser().parse_args([
        "capture-analyze",
        "--output-root",
        str(tmp_path),
        "--no-overlay",
    ])

    command = script.build_analysis_command(
        args,
        recording=tmp_path / "capture",
        analysis_root=tmp_path / "analysis",
    )

    assert "--stride" in command
    assert command[command.index("--stride") + 1] == "1"
    assert "--record" in command
    assert "--record-overlay" not in command
    assert "--predict-trajectory" in command
    assert command[command.index("--sync") + 1] == "frame-index"


def test_find_single_session_requires_exactly_one_recording(tmp_path: Path) -> None:
    script = load_script()
    with pytest.raises(RuntimeError, match="found 0"):
        script.find_single_session(tmp_path)

    session = tmp_path / "one"
    session.mkdir()
    (session / "session.json").write_text("{}")
    assert script.find_single_session(tmp_path) == session

    second = tmp_path / "two"
    second.mkdir()
    (second / "session.json").write_text("{}")
    with pytest.raises(RuntimeError, match="found 2"):
        script.find_single_session(tmp_path)
