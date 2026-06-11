from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.targets.phase.assets import write_phase_assets


@dataclass(frozen=True)
class PhaseCaptureApp:
    target: TargetSpec
    output_dir: Path
    image_size: tuple[int, int] = (1280, 720)
    screen_ppi: float = 0.0

    def run(self) -> dict[str, Any]:
        manifest = write_phase_assets(
            self.target,
            self.output_dir,
            image_size=self.image_size,
            screen_ppi=self.screen_ppi,
        )
        return {
            **manifest,
            "app": "phase_capture",
            "output_dir": str(self.output_dir),
        }
