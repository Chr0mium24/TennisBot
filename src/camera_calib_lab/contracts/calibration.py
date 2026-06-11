from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from camera_calib_lab.contracts.status import ArtifactStatus, json_ready, utc_now_iso


@dataclass(frozen=True)
class ValidationResult:
    validation_id: str
    metrics: dict[str, float | int | None]
    failures: tuple[dict[str, Any], ...] = ()

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class MonoCalibrationResult:
    result_id: str
    method_id: str
    status: ArtifactStatus
    image_size: tuple[int, int]
    camera_matrix: tuple[tuple[float, ...], ...] | None
    dist_coeffs: tuple[float, ...] | None
    metrics: dict[str, float | int | None]
    diagnostics: dict[str, Any] = field(default_factory=dict)
    validation: ValidationResult | None = None
    created_at: str = field(default_factory=utc_now_iso)
    topology: Literal["mono"] = "mono"

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class StereoCalibrationResult:
    result_id: str
    method_id: str
    status: ArtifactStatus
    image_size: tuple[int, int]
    rotation: tuple[tuple[float, ...], ...] | None
    translation: tuple[float, ...] | None
    metrics: dict[str, float | int | None]
    diagnostics: dict[str, Any] = field(default_factory=dict)
    validation: ValidationResult | None = None
    created_at: str = field(default_factory=utc_now_iso)
    topology: Literal["stereo"] = "stereo"

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)
