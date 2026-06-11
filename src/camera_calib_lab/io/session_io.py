from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from camera_calib_lab.contracts.camera import CameraSpec
from camera_calib_lab.contracts.session import CaptureSession, FrameSet
from camera_calib_lab.contracts.target import TargetSpec

SESSION_MANIFEST = "manifest.json"
SESSION_FILE = "session.json"


def read_capture_session(session_root: Path) -> CaptureSession:
    payload = json.loads((session_root / SESSION_FILE).read_text(encoding="utf-8"))
    target_payload = payload["target"]
    camera_payload = payload.get("camera")
    frames = tuple(frame_set_from_payload(frame, session_root) for frame in payload.get("frames", []))
    camera = None if camera_payload is None else CameraSpec(**camera_payload)
    return CaptureSession(
        session_id=str(payload["session_id"]),
        topology=payload["topology"],
        target=TargetSpec(**target_payload),
        frames=frames,
        created_at=str(payload["created_at"]),
        camera=camera,
        stereo_rig=None,
        source=payload.get("source", "real"),
        metadata=payload.get("metadata", {}),
    )


def frame_set_from_payload(payload: dict[str, Any], session_root: Path) -> FrameSet:
    return FrameSet(
        view_id=str(payload["view_id"]),
        camera_id=str(payload["camera_id"]),
        frame_paths=tuple(resolve_session_path(Path(path), session_root) for path in payload.get("frame_paths", [])),
        frame_role=payload["frame_role"],
        metadata=payload.get("metadata", {}),
    )


def resolve_session_path(path: Path, session_root: Path) -> Path:
    if path.is_absolute() or path.exists():
        return path
    candidate = session_root / path
    return candidate if candidate.exists() else path
