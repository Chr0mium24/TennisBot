from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from camera_calib_lab.capture.passive_session import PassiveCaptureRequest, run_passive_capture


@dataclass(frozen=True)
class PassiveCaptureApp:
    request: PassiveCaptureRequest

    def run(self) -> dict[str, Any]:
        return run_passive_capture(self.request)
