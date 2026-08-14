from __future__ import annotations

import argparse
import json
from pathlib import Path

from camera_calib_lab.pipelines.target_pipeline import generate_target_artifact, inspect_target


COMMAND_GROUP = "target"


def configure_target(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    target = subparsers.add_parser("target", help="Generate and inspect calibration targets.")
    target_subparsers = target.add_subparsers(dest="target_command", required=True)
    generate_target = target_subparsers.add_parser("generate", help="Generate a target image.")
    generate_target.add_argument("--target", default="charuco.board")
    generate_target.add_argument("--output", required=True)
    generate_target.add_argument("--width", type=int, default=1600)
    generate_target.add_argument("--height", type=int, default=1100)
    generate_target.add_argument("--margin-px", type=int, default=40)
    generate_target.add_argument("--square-px", type=int, default=80)
    generate_target.add_argument("--spacing-px", type=int, default=72)
    generate_target.add_argument("--screen-ppi", type=float, default=0.0)
    generate_target.set_defaults(handler=target_generate)
    inspect_target_command = target_subparsers.add_parser(
        "inspect",
        help="Inspect a registered target or generated target artifact.",
    )
    inspect_target_command.add_argument("--target", default="")
    inspect_target_command.add_argument("--path", default="")
    inspect_target_command.set_defaults(handler=target_inspect)


def target_generate(args: argparse.Namespace) -> int:
    metadata = generate_target_artifact(
        target_id=str(args.target),
        output_path=Path(args.output),
        width=int(args.width),
        height=int(args.height),
        margin_px=int(args.margin_px),
        square_px=int(args.square_px),
        spacing_px=int(args.spacing_px),
        screen_ppi=float(args.screen_ppi),
    )
    print(json.dumps(metadata, indent=2, sort_keys=True))
    return 0


def target_inspect(args: argparse.Namespace) -> int:
    payload = inspect_target(
        target_id=str(args.target or ""),
        artifact_path=Path(args.path) if args.path else None,
    )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0
