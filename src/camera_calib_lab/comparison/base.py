from __future__ import annotations

from typing import Any, Protocol


class MetricPlugin(Protocol):
    id: str
    name: str

    def compute(self, payload: dict[str, Any]) -> float | int | None:
        ...
