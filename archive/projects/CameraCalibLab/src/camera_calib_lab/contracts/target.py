from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from camera_calib_lab.contracts.status import json_ready


@dataclass(frozen=True)
class TargetSpec:
    target_id: str
    target_type: str
    parameters: dict[str, Any] = field(default_factory=dict)
    physical_units: str = "m"

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)
