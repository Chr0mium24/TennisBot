from __future__ import annotations

import argparse
from pathlib import Path

from tennisbotcv_minimal.config import load_simple_yaml
from tennisbotcv_minimal.pipeline import run_pipeline
from tennisbotcv_minimal.stereo_pipeline import run_stereo_pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the minimal offline TennisBotCV loop.")
    parser.add_argument(
        "--config",
        default="configs/experiments/minimal_offline.yaml",
        help="Path to the experiment config.",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[2]
    config_path = repo_root / args.config
    config = load_simple_yaml(config_path)
    input_mode = str(config.get("input", {}).get("mode", "")).strip()
    if input_mode.startswith("stereo_"):
        output_dir = run_stereo_pipeline(config, repo_root)
    else:
        output_dir = run_pipeline(config, repo_root)
    print(f"Run completed: {output_dir}")
    return 0
