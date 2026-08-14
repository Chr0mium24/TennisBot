from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from camera_calib_lab.contracts.status import json_ready, utc_now_iso


Point2 = tuple[float, float]
Point3 = tuple[float, float, float]


@dataclass(frozen=True)
class ObservationView:
    view_id: str
    camera_id: str
    frame_paths: tuple[Path, ...]
    object_points: tuple[Point3, ...]
    image_points: tuple[Point2, ...]
    ids: tuple[int, ...] = ()
    accepted: bool = True
    rejection_reason: str | None = None
    quality: dict[str, Any] = field(default_factory=dict)

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class ObservationSet:
    observation_id: str
    target_type: str
    topology: Literal["mono", "stereo"]
    image_size: tuple[int, int]
    views: tuple[ObservationView, ...]
    created_at: str = field(default_factory=utc_now_iso)
    metadata: dict[str, Any] = field(default_factory=dict)

    def accepted_views(self) -> tuple[ObservationView, ...]:
        return tuple(view for view in self.views if view.accepted)

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)
