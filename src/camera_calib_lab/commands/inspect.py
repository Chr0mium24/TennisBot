from __future__ import annotations

import argparse
import json
from pathlib import Path

from camera_calib_lab.pipelines.inspect_pipeline import review_ui_manifest


COMMAND_GROUP = "inspect"


def configure_inspect(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    inspect = subparsers.add_parser("inspect", help="Inspect local artifacts and review UI entry points.")
    inspect_subparsers = inspect.add_subparsers(dest="inspect_command", required=True)
    inspect_review = inspect_subparsers.add_parser("review", help="Print the static review UI manifest for an artifact.")
    inspect_review.add_argument("--artifact", default="")
    inspect_review.add_argument("--repo-root", default=".")
    inspect_review.add_argument("--host", default="127.0.0.1")
    inspect_review.add_argument("--port", type=int, default=4173)
    inspect_review.set_defaults(handler=inspect_review_run)


def inspect_review_run(args: argparse.Namespace) -> int:
    artifact_path = Path(args.artifact) if args.artifact else None
    manifest = review_ui_manifest(
        Path(args.repo_root),
        artifact_path=artifact_path,
        host=str(args.host),
        port=int(args.port),
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest.get("status") in {"ready", "partial"} else 1
