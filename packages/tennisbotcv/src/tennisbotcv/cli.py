from __future__ import annotations

import argparse
from pathlib import Path

from tennisbotcv.config import load_simple_yaml
from tennisbotcv.stereo_pipeline import run_stereo_pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the YOLO stereo TennisBotCV loop.")
    parser.add_argument(
        "--config",
        default="yolo/configs/experiments/stereo_video_pair.yaml",
        help="Path to the experiment config.",
    )
    args = parser.parse_args()

    repo_root = _find_repo_root(Path(__file__))
    config_path = repo_root / args.config
    config = load_simple_yaml(config_path)
    input_mode = str(config.get("input", {}).get("mode", "")).strip()
    if not input_mode.startswith("stereo_"):
        raise ValueError(f"Only stereo input modes are supported, got: {input_mode}")
    output_dir = run_stereo_pipeline(config, repo_root)
    print(f"Run completed: {output_dir}")
    return 0


def _find_repo_root(start: Path) -> Path:
    for parent in start.resolve().parents:
        if (parent / "pyproject.toml").is_file() and (parent / "packages").is_dir():
            return parent
    raise RuntimeError("Could not find TennisBotCV repository root")
