from __future__ import annotations

from typing import Any, Protocol


class SimulatorPlugin(Protocol):
    id: str
    name: str

    def simulate(self, config: dict[str, Any]) -> dict[str, Any]:
        ...
