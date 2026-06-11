from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from camera_calib_lab.contracts.calibration import MonoCalibrationResult, StereoCalibrationResult
from camera_calib_lab.contracts.observations import ObservationSet


class SolverPlugin(Protocol):
    id: str
    name: str
    topology: str

    def solve(self, observations: ObservationSet) -> MonoCalibrationResult | StereoCalibrationResult:
        ...


@dataclass(frozen=True)
class SolverNotImplemented:
    id: str
    name: str
    topology: str

    def solve(self, observations: ObservationSet) -> MonoCalibrationResult | StereoCalibrationResult:
        raise NotImplementedError(f"{self.id} solver is registered but not ported yet for {observations.observation_id}")
