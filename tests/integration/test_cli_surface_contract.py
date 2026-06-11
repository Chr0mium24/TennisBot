from __future__ import annotations

import pytest

from camera_calib_lab.cli import main


def _help_text(args: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    with pytest.raises(SystemExit) as exc_info:
        main([*args, "--help"])
    assert exc_info.value.code == 0
    return capsys.readouterr().out


def test_top_level_cli_lists_the_documented_command_surface(capsys: pytest.CaptureFixture[str]) -> None:
    help_text = _help_text([], capsys)

    for command in (
        "plugins",
        "target",
        "capture",
        "detect",
        "calibrate",
        "compare",
        "simulate",
        "inspect",
        "hardware",
        "experiment",
        "package",
    ):
        assert command in help_text


@pytest.mark.parametrize(
    ("command", "subcommands"),
    (
        ("target", ("generate", "inspect")),
        ("capture", ("passive", "passive-gui", "phase-gui", "audit", "detect")),
        ("detect", ("run",)),
        ("calibrate", ("run",)),
        ("compare", ("mono", "stereo")),
        ("simulate", ("session", "phase-pattern", "pose-coverage", "predict")),
        ("inspect", ("review",)),
        ("hardware", ("probe", "status", "validate", "evidence", "finalize", "audit", "complete")),
        ("experiment", ("run",)),
        ("package", ("export", "verify")),
    ),
)
def test_cli_groups_list_the_documented_subcommands(
    command: str,
    subcommands: tuple[str, ...],
    capsys: pytest.CaptureFixture[str],
) -> None:
    help_text = _help_text([command], capsys)

    for subcommand in subcommands:
        assert subcommand in help_text


@pytest.mark.parametrize(
    ("args", "required_flags"),
    (
        (["target", "generate"], ("--target", "--output")),
        (["capture", "passive"], ("--config", "--output")),
        (["capture", "phase-gui"], ("--config", "--output")),
        (["detect", "run"], ("--session", "--method", "--output")),
        (["calibrate", "run"], ("--session", "--method", "--output")),
        (["compare", "mono"], ("--config", "--session", "--output")),
        (["compare", "stereo"], ("--config", "--output")),
        (["experiment", "run"], ("--config", "--output")),
        (["package", "export"], ("--run", "--output")),
        (["package", "verify"], ("--package-dir", "--output")),
    ),
)
def test_key_cli_commands_keep_config_or_artifact_path_flags(
    args: list[str],
    required_flags: tuple[str, ...],
    capsys: pytest.CaptureFixture[str],
) -> None:
    help_text = _help_text(args, capsys)

    for flag in required_flags:
        assert flag in help_text
