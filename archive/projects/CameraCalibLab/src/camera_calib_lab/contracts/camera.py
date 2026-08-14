from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from camera_calib_lab.contracts.status import json_ready


@dataclass(frozen=True)
class CameraSpec:
    camera_id: str
    width_px: int
    height_px: int
    fps: float | None = None
    device: str | None = None
    model: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class StereoRigSpec:
    left: CameraSpec
    right: CameraSpec
    rig_id: str = "stereo"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)
