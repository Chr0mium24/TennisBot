from __future__ import annotations

from typing import Protocol

from camera_calib_lab.contracts.calibration import MonoCalibrationResult, StereoCalibrationResult
from camera_calib_lab.contracts.observations import ObservationSet


class SolverPlugin(Protocol):
    id: str
    name: str
    topology: str

    def solve(self, observations: ObservationSet) -> MonoCalibrationResult | StereoCalibrationResult:
        ...
