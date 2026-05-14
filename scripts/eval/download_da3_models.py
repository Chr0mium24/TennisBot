#!/usr/bin/env python3
"""Download Depth Anything 3 model checkpoints."""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

from huggingface_hub import snapshot_download


def download_model(repo_id: str, local_dir: Path) -> None:
    if local_dir.exists() and any(local_dir.iterdir()):
        print(f"Model {repo_id} already exists at {local_dir}, skipping download.")
        return
    print(f"Downloading {repo_id} -> {local_dir} ...")
    local_dir.mkdir(parents=True, exist_ok=True)
    # Use hf-mirror endpoint and disable symlinks
    snapshot_download(
        repo_id=repo_id,
        local_dir=str(local_dir),
        local_dir_use_symlinks=False,
        endpoint=os.environ.get("HF_ENDPOINT", "https://hf-mirror.com"),
    )
    print(f"Downloaded {repo_id} successfully.")


def main() -> int:
    repo_root = Path(__file__).resolve().parents[2]
    models_dir = repo_root / "models" / "da3"

    # DA3-LARGE-1.1: relative depth + pose estimation (Apache 2.0)
    download_model("depth-anything/DA3-LARGE-1.1", models_dir / "DA3-LARGE-1.1")

    # DA3METRIC-LARGE: metric depth in meters (Apache 2.0)
    download_model("depth-anything/DA3METRIC-LARGE", models_dir / "DA3METRIC-LARGE")

    print("All models downloaded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
