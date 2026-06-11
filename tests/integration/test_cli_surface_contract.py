from __future__ import annotations

from pathlib import Path

import pytest

from camera_calib_lab.cli import main


HARDWARE_PROTOCOL_PATH = Path("docs/hardware_validation_protocol_20260611.md")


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
        ("capture", ("passive", "passive-gui", "phase-gui", "audit", "audit-phase", "detect")),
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


@pytest.mark.parametrize(
    "args",
    (
        ["hardware", "probe"],
        ["hardware", "status"],
        ["target", "generate"],
        ["capture", "passive-gui"],
        ["capture", "audit"],
        ["calibrate", "run"],
        ["compare", "mono"],
        ["capture", "phase-gui"],
        ["hardware", "finalize"],
        ["hardware", "audit"],
        ["hardware", "complete"],
    ),
)
def test_hardware_protocol_documented_commands_exist_in_cli(
    args: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    protocol = HARDWARE_PROTOCOL_PATH.read_text(encoding="utf-8")

    assert f"uv run camera-calib-lab {' '.join(args)}" in protocol
    assert "usage:" in _help_text(args, capsys)


@pytest.mark.parametrize(
    ("args", "required_flags"),
    (
        (["hardware", "probe"], ("--output",)),
        (
            ["hardware", "status"],
            (
                "--hardware-audit-output",
                "--hardware-audit-markdown-output",
                "--hardware-completion-output",
                "--hardware-completion-markdown-output",
                "--completion-audit",
                "--completion-audit-output",
                "--output",
                "--markdown-output",
            ),
        ),
        (["target", "generate"], ("--target", "--output", "--width", "--height")),
        (["capture", "passive-gui"], ("--config", "--output", "--views", "--device")),
        (["capture", "audit"], ("--session", "--output")),
        (["calibrate", "run"], ("--session", "--method", "--output")),
        (["compare", "mono"], ("--session", "--methods", "--output")),
        (["capture", "phase-gui"], ("--config", "--output", "--views", "--device")),
        (
            ["hardware", "finalize"],
            (
                "--probe-report",
                "--capture-audit",
                "--phase-comparison",
                "--hardware-audit-output",
                "--hardware-audit-markdown-output",
                "--hardware-completion-output",
                "--hardware-completion-markdown-output",
                "--completion-audit",
                "--completion-audit-output",
            ),
        ),
        (
            ["hardware", "audit"],
            ("--status", "--evidence", "--completion-audit", "--completion-audit-output"),
        ),
        (
            ["hardware", "complete"],
            (
                "--status",
                "--evidence",
                "--hardware-audit",
                "--hardware-audit-markdown",
                "--completion-audit",
                "--output",
                "--markdown-output",
            ),
        ),
    ),
)
def test_hardware_protocol_cli_flags_stay_available(
    args: list[str],
    required_flags: tuple[str, ...],
    capsys: pytest.CaptureFixture[str],
) -> None:
    help_text = _help_text(args, capsys)

    for flag in required_flags:
        assert flag in help_text
