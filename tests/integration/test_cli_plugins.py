from __future__ import annotations

import json

from camera_calib_lab.cli import main


def test_cli_lists_builtin_plugins(capsys) -> None:
    exit_code = main(["plugins", "list"])

    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert "charuco.board" in output["targets"]
    assert "charuco.mono.opencv" in output["methods"]
    assert "mono.opencv_intrinsics" in output["solvers"]
