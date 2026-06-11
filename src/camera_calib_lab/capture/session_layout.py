from __future__ import annotations

from pathlib import Path


def view_dir(session_root: Path, camera_id: str, view_id: str) -> Path:
    return session_root / camera_id / view_id
