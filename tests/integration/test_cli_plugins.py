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
