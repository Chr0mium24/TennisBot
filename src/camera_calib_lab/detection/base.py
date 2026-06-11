from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from camera_calib_lab.contracts.observations import ObservationSet
from camera_calib_lab.contracts.session import CaptureSession


class DetectorPlugin(Protocol):
    id: str
    name: str
    target_types: tuple[str, ...]

    def detect(self, session: CaptureSession) -> ObservationSet:
        ...


@dataclass(frozen=True)
class DetectorNotImplemented:
    id: str
    name: str
    target_types: tuple[str, ...]

    def detect(self, session: CaptureSession) -> ObservationSet:
        raise NotImplementedError(f"{self.id} detector is registered but not ported yet for {session.session_id}")
