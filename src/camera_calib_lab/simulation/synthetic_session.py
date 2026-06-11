from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from camera_calib_lab.registries.simulators import register_simulator


@dataclass(frozen=True)
class SyntheticSessionSimulator:
    id: str = "synthetic.session"
    name: str = "Synthetic calibration session"

    def simulate(self, config: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": "blocked",
            "reason": "synthetic session generation is registered but not implemented yet",
            "config": config,
        }


register_simulator(SyntheticSessionSimulator())
