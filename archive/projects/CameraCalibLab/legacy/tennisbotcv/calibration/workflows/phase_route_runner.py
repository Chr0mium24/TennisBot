from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Any

from tennisbotcv.calibration.models import ArtifactStatus, json_ready


REPO_ROOT = Path(__file__).resolve().parents[6]
CALIBRATION_CLI = REPO_ROOT / "scripts" / "calibration" / "calibration_cli.py"
DEFAULT_RUNS_ROOT = "runs/calibration_precision_rehearsal"
DEFAULT_LEFT_ROOT = "captures/left"
DEFAULT_RIGHT_ROOT = "captures/right"
DEFAULT_LEFT_BATCH_MANIFEST = "captures/left/phase_capture_batch.json"
DEFAULT_RIGHT_BATCH_MANIFEST = "captures/right/phase_capture_batch.json"


@dataclass(frozen=True)
class RouteStep:
    name: str
    command: list[str]


@dataclass(frozen=True)
class RouteStepResult:
    name: str
    command: list[str]
    returncode: int
    stdout: str
    stderr: str
    status: ArtifactStatus

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseRouteRunReport:
    status: ArtifactStatus
    completed_steps: int
    executed_steps: int
    planned_steps: int
    steps: list[RouteStepResult]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseRouteHandoffInvocation:
    command: list[str]
    returncode: int
    stdout: str
    stderr: str
    result: str

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def apply_session_dir_defaults(args: argparse.Namespace) -> argparse.Namespace:
    if not args.session_dir:
        return args
    session_dir = Path(args.session_dir)
    args.build_batches = True
    if args.runs_root == DEFAULT_RUNS_ROOT:
        args.runs_root = str(session_dir / "runs")
    if args.left_root == DEFAULT_LEFT_ROOT:
        args.left_root = str(session_dir / "left")
    if args.right_root == DEFAULT_RIGHT_ROOT:
        args.right_root = str(session_dir / "right")
    if args.left_batch_manifest == DEFAULT_LEFT_BATCH_MANIFEST:
        args.left_batch_manifest = str(Path(args.left_root) / "phase_capture_batch.json")
    if args.right_batch_manifest == DEFAULT_RIGHT_BATCH_MANIFEST:
        args.right_batch_manifest = str(Path(args.right_root) / "phase_capture_batch.json")
    return args


def route_steps(
    args: argparse.Namespace,
    runs_root: Path,
    left_batch_manifest: str,
    right_batch_manifest: str,
) -> list[RouteStep]:
    left_sequences = runs_root / "phase_capture_sequences_left"
    right_sequences = runs_root / "phase_capture_sequences_right"
    left_mono = runs_root / "phase_capture_real_calibration_left"
    right_mono = runs_root / "phase_capture_real_calibration_right"
    stereo = runs_root / "phase_capture_stereo_calibration"
    scorecard = runs_root / "route_scorecard"
    algorithm_matrix = runs_root / "algorithm_route_matrix"
    readiness = runs_root / "route_readiness"
    package = runs_root / "phase_calibration_package"
    steps = []
    if args.session_dir:
        steps.append(session_audit_step(args, runs_root))
    if args.build_batches:
        steps.append(batch_build_step(args, runs_root, left_batch_manifest, right_batch_manifest))
    if not args.skip_preflight:
        steps.append(preflight_step(args, runs_root, left_batch_manifest, right_batch_manifest))
    steps.extend(
        [
            RouteStep(
                "left_capture_batch_gate",
                [
                    sys.executable,
                    str(CALIBRATION_CLI),
                    "capture",
                    "validate-batch",
                    "--batch-manifest",
                    left_batch_manifest,
                    "--output",
                    str(left_sequences),
                ],
            ),
            RouteStep(
                "right_capture_batch_gate",
                [
                    sys.executable,
                    str(CALIBRATION_CLI),
                    "capture",
                    "validate-batch",
                    "--batch-manifest",
                    right_batch_manifest,
                    "--output",
                    str(right_sequences),
                ],
            ),
            RouteStep(
                "left_real_phase_calibration",
                mono_command(args, left_sequences, left_mono),
            ),
            RouteStep(
                "right_real_phase_calibration",
                mono_command(args, right_sequences, right_mono),
            ),
            RouteStep(
                "real_phase_stereo_calibration",
                [
                    sys.executable,
                    str(CALIBRATION_CLI),
                    "calibrate",
                    "stereo-phase",
                    "--manifest",
                    args.manifest,
                    "--left-root",
                    str(left_sequences),
                    "--right-root",
                    str(right_sequences),
                    "--left-mono-calibration",
                    str(left_mono / "result.json"),
                    "--right-mono-calibration",
                    str(right_mono / "result.json"),
                    "--output",
                    str(stereo),
                    "--min-pairs",
                    str(args.min_pairs),
                    "--validation-pairs",
                    str(args.stereo_validation_pairs),
                    "--cross-validation-folds",
                    str(args.stereo_cv_folds),
                ],
            ),
            RouteStep(
                "route_scorecard",
                scorecard_command(runs_root, scorecard),
            ),
            RouteStep(
                "algorithm_route_matrix",
                algorithm_matrix_command(runs_root, scorecard, algorithm_matrix),
            ),
            RouteStep(
                "route_readiness",
                readiness_command(args, runs_root, scorecard, readiness),
            ),
            RouteStep(
                "final_calibration_package",
                package_command(runs_root, left_mono, right_mono, stereo, readiness, package),
            ),
            RouteStep(
                "final_package_verification",
                package_verification_command(package),
            ),
        ]
    )
    return steps


def preflight_only_steps(
    args: argparse.Namespace,
    runs_root: Path,
    left_batch_manifest: str,
    right_batch_manifest: str,
) -> list[RouteStep]:
    steps = []
    if args.build_batches:
        if args.session_dir:
            steps.append(session_audit_step(args, runs_root))
        steps.append(batch_build_step(args, runs_root, left_batch_manifest, right_batch_manifest))
    steps.append(preflight_step(args, runs_root, left_batch_manifest, right_batch_manifest))
    return steps


def session_audit_step(args: argparse.Namespace, runs_root: Path) -> RouteStep:
    return RouteStep(
        "session_capture_audit",
        [
            sys.executable,
            str(CALIBRATION_CLI),
            "capture",
            "audit-session",
            "--session-dir",
            args.session_dir,
            "--manifest",
            args.manifest,
            "--output",
            str(runs_root / "phase_capture_session_audit"),
            "--view-glob",
            args.view_glob,
            "--min-views",
            str(args.min_views),
            "--min-pairs",
            str(args.min_pairs),
            "--min-frame-dynamic-range",
            str(args.min_session_frame_dynamic_range),
            "--max-sequence-mean-residual",
            str(args.max_session_sequence_mean_residual),
            "--min-sequence-mean-correlation",
            str(args.min_session_sequence_mean_correlation),
        ],
    )


def batch_build_step(
    args: argparse.Namespace,
    runs_root: Path,
    left_batch_manifest: str,
    right_batch_manifest: str,
) -> RouteStep:
    return RouteStep(
        "build_capture_batches",
        [
            sys.executable,
            str(CALIBRATION_CLI),
            "capture",
            "build-batches",
            "--manifest",
            args.manifest,
            "--left-root",
            args.left_root,
            "--right-root",
            args.right_root,
            "--view-glob",
            args.view_glob,
            "--left-batch-output",
            left_batch_manifest,
            "--right-batch-output",
            right_batch_manifest,
            "--output",
            str(runs_root / "phase_capture_batch_build"),
            "--min-views",
            str(args.min_views),
            "--min-pairs",
            str(args.min_pairs),
        ],
    )


def preflight_step(
    args: argparse.Namespace,
    runs_root: Path,
    left_batch_manifest: str,
    right_batch_manifest: str,
) -> RouteStep:
    command = [
        sys.executable,
        str(CALIBRATION_CLI),
        "capture",
        "preflight",
        "--manifest",
        args.manifest,
        "--left-batch-manifest",
        left_batch_manifest,
        "--right-batch-manifest",
        right_batch_manifest,
        "--output",
        str(runs_root / "phase_capture_route_preflight"),
        "--min-views",
        str(args.min_views),
        "--min-pairs",
        str(args.min_pairs),
        "--min-center-span-x",
        str(args.min_center_span_x),
        "--min-center-span-y",
        str(args.min_center_span_y),
        "--min-area-range-ratio",
        str(args.min_area_range_ratio),
    ]
    if args.allow_weak_coverage:
        command.append("--allow-weak-coverage")
    return RouteStep("paired_capture_preflight", command)


def effective_left_batch_manifest(args: argparse.Namespace) -> str:
    if (
        args.build_batches
        and args.left_batch_manifest == DEFAULT_LEFT_BATCH_MANIFEST
        and args.left_root != DEFAULT_LEFT_ROOT
    ):
        return str(Path(args.left_root) / "phase_capture_batch.json")
    return args.left_batch_manifest


def effective_right_batch_manifest(args: argparse.Namespace) -> str:
    if (
        args.build_batches
        and args.right_batch_manifest == DEFAULT_RIGHT_BATCH_MANIFEST
        and args.right_root != DEFAULT_RIGHT_ROOT
    ):
        return str(Path(args.right_root) / "phase_capture_batch.json")
    return args.right_batch_manifest


def mono_command(args: argparse.Namespace, capture_root: Path, output: Path) -> list[str]:
    return [
        sys.executable,
        str(CALIBRATION_CLI),
        "calibrate",
        "mono-phase",
        "--manifest",
        args.manifest,
        "--capture-root",
        str(capture_root),
        "--output",
        str(output),
        "--min-views",
        str(args.min_views),
        "--validation-views",
        str(args.validation_views),
        "--cross-validation-folds",
        str(args.mono_cv_folds),
    ]


def scorecard_command(runs_root: Path, output: Path) -> list[str]:
    command = [
        sys.executable,
        str(CALIBRATION_CLI),
        "route",
        "scorecard",
        "--runs-root",
        str(runs_root),
        "--output",
        str(output),
    ]
    default_root = Path(DEFAULT_RUNS_ROOT)
    if runs_root != default_root:
        command.extend(["--required-source-root", str(default_root)])
    return command


def algorithm_matrix_command(runs_root: Path, scorecard: Path, output: Path) -> list[str]:
    command = [
        sys.executable,
        str(CALIBRATION_CLI),
        "route",
        "algorithm-matrix",
        "--runs-root",
        str(runs_root),
        "--scorecard",
        str(scorecard / "scorecard.json"),
        "--output",
        str(output),
    ]
    default_root = Path(DEFAULT_RUNS_ROOT)
    if runs_root != default_root:
        command.extend(["--required-source-root", str(default_root)])
    return command


def readiness_command(args: argparse.Namespace, runs_root: Path, scorecard: Path, output: Path) -> list[str]:
    command = [
        sys.executable,
        str(CALIBRATION_CLI),
        "route",
        "readiness",
        "--runs-root",
        str(runs_root),
        "--scorecard",
        str(scorecard / "scorecard.json"),
        "--output",
        str(output),
        "--max-validation-rms",
        str(args.max_validation_rms),
        "--max-cv-rms",
        str(args.max_cv_rms),
        "--max-stereo-rms",
        str(args.max_stereo_rms),
    ]
    default_root = Path(DEFAULT_RUNS_ROOT)
    if runs_root != default_root:
        command.extend(["--required-source-root", str(default_root)])
    if args.allow_blocked_readiness:
        command.append("--allow-blocked-exit")
    return command


def package_command(
    runs_root: Path,
    left_mono: Path,
    right_mono: Path,
    stereo: Path,
    readiness: Path,
    output: Path,
) -> list[str]:
    return [
        sys.executable,
        str(CALIBRATION_CLI),
        "package",
        "export",
        "--runs-root",
        str(runs_root),
        "--left-mono",
        str(left_mono / "result.json"),
        "--right-mono",
        str(right_mono / "result.json"),
        "--stereo",
        str(stereo / "result.json"),
        "--readiness",
        str(readiness / "readiness.json"),
        "--output",
        str(output),
    ]


def package_verification_command(package: Path) -> list[str]:
    return [
        sys.executable,
        str(CALIBRATION_CLI),
        "package",
        "verify",
        "--package-dir",
        str(package),
        "--output",
        str(package / "verification"),
    ]


def run_steps(steps: list[RouteStep]) -> dict[str, Any]:
    rows: list[RouteStepResult] = []
    for step in steps:
        print(f"step={step.name}", flush=True)
        completed = subprocess.run(step.command, capture_output=True, text=True, check=False)
        row = RouteStepResult(
            name=step.name,
            command=step.command,
            returncode=int(completed.returncode),
            stdout=completed.stdout,
            stderr=completed.stderr,
            status=ArtifactStatus.READY if completed.returncode == 0 else ArtifactStatus.BLOCKED,
        )
        rows.append(row)
        if completed.returncode != 0:
            break
    completed_steps = sum(1 for row in rows if row.returncode == 0)
    return PhaseRouteRunReport(
        status=ArtifactStatus.READY if completed_steps == len(steps) else ArtifactStatus.BLOCKED,
        completed_steps=completed_steps,
        executed_steps=len(rows),
        planned_steps=len(steps),
        steps=rows,
    ).to_json_dict()


def run_handoff(args: argparse.Namespace, runs_root: Path) -> dict[str, Any]:
    command = [
        sys.executable,
        str(CALIBRATION_CLI),
        "route",
        "handoff",
        "--runs-root",
        str(runs_root),
        "--allow-blocked-exit",
    ]
    if args.session_dir:
        command.extend(["--session-dir", args.session_dir])
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    return PhaseRouteHandoffInvocation(
        command=command,
        returncode=int(completed.returncode),
        stdout=completed.stdout,
        stderr=completed.stderr,
        result=str(runs_root / "phase_capture_route_handoff" / "result.json"),
    ).to_json_dict()


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Real Phase Capture Route Run",
        "",
        f"- status: {report['status']}",
        f"- completed steps: {report['completed_steps']} / {report.get('planned_steps', len(report['steps']))}",
        f"- executed steps: {report.get('executed_steps', len(report['steps']))}",
        "",
        "| step | status | returncode |",
        "|---|---|---:|",
    ]
    for step in report["steps"]:
        lines.append(f"| {step['name']} | {step['status']} | {step['returncode']} |")
    if report.get("handoff"):
        lines.extend(
            [
                "",
                "## Handoff",
                "",
                f"- result: {report['handoff']['result']}",
                f"- returncode: {report['handoff']['returncode']}",
            ]
        )
    lines.append("")
    lines.append(
        "Interpretation: this runner executes the real left/right phase capture, mono validation, stereo validation, scorecard, and readiness route."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_command(command: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)
