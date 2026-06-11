from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from camera_calib_lab.contracts.target import TargetSpec


class TargetPlugin(Protocol):
    id: str
    name: str
    target_type: str

    def default_spec(self) -> TargetSpec:
        ...


@dataclass(frozen=True)
class StaticTargetPlugin:
    id: str
    name: str
    target_type: str
    parameters: dict[str, Any] = field(default_factory=dict)
    physical_units: str = "m"

    def default_spec(self) -> TargetSpec:
        return TargetSpec(
            target_id=self.id,
            target_type=self.target_type,
            parameters=self.parameters,
            physical_units=self.physical_units,
        )
