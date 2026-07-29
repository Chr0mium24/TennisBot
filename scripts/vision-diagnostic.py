#!/usr/bin/env python3

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
from typing import Sequence

from process_utils import REPO_ROOT, display_command, process_env


DEFAULT_MODEL = REPO_ROOT / "artifacts/models/tennis_ball_yolo/model.pt"
DEFAULT_CALIBRATION = REPO_ROOT / "artifacts/calibration/stereo_cam1_cam2"
DEFAULT_OUTPUT_ROOT = REPO_ROOT / "runs/vision-diagnostic"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vision-diagnostic.py",
        description="Capture a short full-rate stereo clip, then analyze it offline.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    capture = subparsers.add_parser("capture-analyze")
    capture.add_argument("--duration", type=positive_float, default=5.0)
    capture.add_argument("--session")
    capture.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    capture.add_argument("--devices", help="Comma-separated left,right V4L2 devices")
    capture.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    capture.add_argument("--calibration-package", type=Path, default=DEFAULT_CALIBRATION)
    capture.add_argument("--conf", type=float, default=0.05)
    capture.add_argument("--iou", type=float, default=0.5)
    capture.add_argument("--imgsz", type=int, default=1536)
    capture.add_argument("--yolo-device")
    capture.add_argument("--sync", choices=("frame-index", "pts"), default="frame-index")
    capture.add_argument("--max-pair-delta-ms", type=nonnegative_float, default=10.0)
    capture.add_argument("--overlay", action=argparse.BooleanOptionalAction, default=True)
    capture.add_argument("--gui", action="store_true")
    capture.add_argument("--cuda", action="store_true")
    capture.add_argument("--dry-run", action="store_true")
    return parser


def positive_float(value: str) -> float:
    result = float(value)
    if result <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return result


def nonnegative_float(value: str) -> float:
    result = float(value)
    if result < 0:
        raise argparse.ArgumentTypeError("must be non-negative")
    return result


def default_session_name() -> str:
    return "capture_analyze_" + datetime.now().strftime("%Y%m%d_%H%M%S")


def build_capture_command(args: argparse.Namespace, capture_root: Path) -> list[str]:
    command = [
        "uv",
        "run",
        "scripts/record.py",
        "stereo",
        "--duration",
        format(args.duration, "g"),
        "--out-root",
        str(capture_root),
        "--no-preview",
        "--parallel",
        "--soft-sync",
    ]
    if args.devices:
        command.extend(["--devices", args.devices])
    if args.dry_run:
        command.append("--dry-run")
    return command


def build_analysis_command(
    args: argparse.Namespace,
    *,
    recording: Path,
    analysis_root: Path,
) -> list[str]:
    command = ["uv", "run", "scripts/test.py"]
    if args.cuda:
        command.append("--cuda")
    command.extend(
        [
            "replay",
            "stereo",
            "--recording",
            str(recording),
            "--calibration-package",
            str(args.calibration_package),
            "--model",
            str(args.model),
            "--conf",
            format(args.conf, "g"),
            "--iou",
            format(args.iou, "g"),
            "--imgsz",
            str(args.imgsz),
            "--sync",
            args.sync,
            "--max-pair-delta-ms",
            format(args.max_pair_delta_ms, "g"),
            "--stride",
            "1",
            "--record",
            "--record-root",
            str(analysis_root),
            "--record-session",
            "result",
            "--predict-trajectory",
        ]
    )
    if args.yolo_device:
        command.extend(["--yolo-device", args.yolo_device])
    if args.overlay:
        command.append("--record-overlay")
    if args.gui:
        command.append("--gui")
    if args.dry_run:
        command.append("--dry-run")
    return command


def find_single_session(root: Path) -> Path:
    sessions = sorted(path.parent for path in root.glob("*/session.json"))
    if len(sessions) != 1:
        raise RuntimeError(f"expected one recording session under {root}, found {len(sessions)}")
    return sessions[0]


def run_command(command: Sequence[str]) -> int:
    print(f"running: {display_command(command)}", flush=True)
    return subprocess.run(
        list(command),
        cwd=REPO_ROOT,
        env=process_env(),
        check=False,
    ).returncode


def run_capture_analyze(args: argparse.Namespace) -> int:
    session_name = args.session or default_session_name()
    session_dir = args.output_root.expanduser().resolve() / session_name
    capture_root = session_dir / "capture"
    analysis_root = session_dir / "analysis"
    if session_dir.exists() and not args.dry_run:
        raise RuntimeError(f"session already exists: {session_dir}")

    capture_command = build_capture_command(args, capture_root)
    if args.dry_run:
        planned_recording = capture_root / "<recording-session>"
        analysis_command = build_analysis_command(
            args,
            recording=planned_recording,
            analysis_root=analysis_root,
        )
        print(
            json.dumps(
                {
                    "mode": "capture-analyze",
                    "real_time_closed_loop": False,
                    "session_dir": str(session_dir),
                    "capture_command": display_command(capture_command),
                    "analysis_command": display_command(analysis_command),
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    capture_code = run_command(capture_command)
    if capture_code != 0:
        return capture_code

    recording = find_single_session(capture_root)
    analysis_command = build_analysis_command(
        args,
        recording=recording,
        analysis_root=analysis_root,
    )
    analysis_code = run_command(analysis_command)
    manifest = {
        "schema_version": "tennisbot.capture_analyze.v1",
        "created_at_local": datetime.now().isoformat(timespec="seconds"),
        "real_time_closed_loop": False,
        "publishes_control_target": False,
        "duration_s": args.duration,
        "recording": str(recording),
        "analysis": str(analysis_root / "result"),
        "capture_command": display_command(capture_command),
        "analysis_command": display_command(analysis_command),
        "analysis_exit_code": analysis_code,
    }
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "pipeline.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"capture_session={recording}", flush=True)
    print(f"analysis_session={analysis_root / 'result'}", flush=True)
    return analysis_code


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "capture-analyze":
            return run_capture_analyze(args)
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 2
    raise AssertionError(f"unsupported command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
