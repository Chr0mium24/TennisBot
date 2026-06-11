from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from camera_calib_lab.contracts.camera import CameraSpec, StereoRigSpec
from camera_calib_lab.contracts.status import json_ready, utc_now_iso
from camera_calib_lab.contracts.target import TargetSpec


@dataclass(frozen=True)
class FrameSet:
    view_id: str
    camera_id: str
    frame_paths: tuple[Path, ...]
    frame_role: Literal["passive", "phase_sequence"]
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class CaptureSession:
    session_id: str
    topology: Literal["mono", "stereo"]
    target: TargetSpec
    frames: tuple[FrameSet, ...]
    created_at: str = field(default_factory=utc_now_iso)
    camera: CameraSpec | None = None
    stereo_rig: StereoRigSpec | None = None
    source: Literal["real", "synthetic"] = "real"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)
