from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class MethodPlugin(Protocol):
    id: str
    name: str
    topology: str
    target_id: str
    detector_id: str
    solver_id: str
    metric_ids: tuple[str, ...]


@dataclass(frozen=True)
class CalibrationMethod:
    id: str
    name: str
    topology: str
    target_id: str
    detector_id: str
    solver_id: str
    metric_ids: tuple[str, ...]
    gate_id: str | None = None
