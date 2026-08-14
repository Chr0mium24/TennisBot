from __future__ import annotations

from pathlib import Path
from typing import Any

from camera_calib_lab.app.review_app import review_app_manifest


PIPELINE = "inspect"


def review_ui_manifest(
    repo_root: Path,
    *,
    artifact_path: Path | None = None,
    host: str = "127.0.0.1",
    port: int = 4173,
) -> dict[str, Any]:
    return review_app_manifest(
        repo_root,
        artifact_path=artifact_path,
        host=host,
        port=port,
    )
