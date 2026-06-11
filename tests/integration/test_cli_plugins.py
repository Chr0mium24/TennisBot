from __future__ import annotations

import json

import pytest

from camera_calib_lab.cli import main


def test_cli_lists_builtin_plugins(capsys) -> None:
    exit_code = main(["plugins", "list"])

    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert "charuco.board" in output["targets"]
    assert "charuco.mono.opencv" in output["methods"]
    assert "mono.opencv_intrinsics" in output["solvers"]


def test_top_level_help_lists_detect(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    assert "detect" in capsys.readouterr().out


def test_top_level_help_lists_inspect(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    assert "inspect" in capsys.readouterr().out


def test_inspect_review_prints_review_app_manifest(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(
        [
            "inspect",
            "review",
            "--artifact",
            "runs/experiments/smoke/result.json",
            "--repo-root",
            ".",
            "--port",
            "4199",
        ]
    )

    assert exit_code == 0
    manifest = json.loads(capsys.readouterr().out)
    assert manifest["kind"] == "review_app"
    assert manifest["artifact_path"] == "runs/experiments/smoke/result.json"
    assert manifest["url"].startswith("http://127.0.0.1:4199/frontend/review/dist/index.html")
    assert "artifact=runs/experiments/smoke/result.json" in manifest["url"]
    assert manifest["serve_command"][:2] == ["bun", "./scripts/serve.ts"]
