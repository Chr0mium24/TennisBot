from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any


class ArtifactStatus(StrEnum):
    READY = "ready"
    PARTIAL = "partial"
    BLOCKED = "blocked"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def json_ready(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {key: json_ready(item) for key, item in asdict(value).items()}
    if isinstance(value, StrEnum):
        return str(value)
    if isinstance(value, dict):
        return {str(key): json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_ready(item) for item in value]
    return value


@dataclass(frozen=True)
class CalibrationArtifact:
    schema_version: int
    status: ArtifactStatus
    created_at: str = field(default_factory=utc_now_iso)

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class ValidationGateResult:
    name: str
    accepted: bool
    reason: str
    severity: str = "blocker"
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class RobustStereoBallSettings:
    iterations: int
    subset_size: int
    essential_threshold: float
    inlier_angle_deg: float
    min_inliers: int
    refine_rounds: int
    seed: int
    right_frame_offset: int
    auto_frame_offset_search_radius: int
    max_pairs: int

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class RobustStereoBallScore:
    source: str
    inliers: int
    all_angle_rms_deg: float
    inlier_angle_rms_deg: float
    all_ray_distance_rms_m: float
    inlier_ray_distance_rms_m: float
    all_positive_depth_ratio: float
    inlier_positive_depth_ratio: float

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class StereoExtrinsicsPayload:
    rotation: list[list[float]]
    translation: list[list[float]]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class RobustStereoBallMatchPreview:
    frame_id: int
    source: str
    left_xy: list[float]
    right_xy: list[float]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class RobustStereoBallReport:
    created_at: str
    method: str
    notes: str
    seed_calibration: str
    match_count: int
    baseline_m: float
    settings: RobustStereoBallSettings
    seed_score: RobustStereoBallScore
    best_score: RobustStereoBallScore
    optimized_extrinsics: StereoExtrinsicsPayload
    seed_extrinsics: StereoExtrinsicsPayload
    matches_preview: list[RobustStereoBallMatchPreview]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class CharucoMonoSource:
    ssh_path: str
    local_image_dir: str
    selection: str

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class CharucoMonoDetectionSummary:
    detect_width: int
    image_size: list[int]
    scale_x_to_image: float
    scale_y_to_image: float
    opencv_reprojection_error_px: float
    reprojection_error_px: float

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class CharucoBoardSummary:
    squares_x: int
    squares_y: int
    dictionary: str
    square_length_m: float
    marker_length_m: float
    measured_square_length_mm: float

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class CharucoMonoCalibrationReport:
    camera: str
    model: str
    created_at: str
    source: CharucoMonoSource
    detection: CharucoMonoDetectionSummary
    board: CharucoBoardSummary
    image_size: list[int]
    image_count: int
    valid_image_count: int
    reprojection_error: float
    camera_matrix: list[list[float]]
    camera_matrix_detection: list[list[float]]
    dist_coeffs: list[list[float]]
    per_image: list[dict[str, Any]]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class CharucoStereoIntrinsicsSource:
    mode: str
    left_path: str | None = None
    right_path: str | None = None

    def to_json_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"mode": self.mode}
        if self.left_path is not None:
            payload["left_path"] = self.left_path
        if self.right_path is not None:
            payload["right_path"] = self.right_path
        return payload


@dataclass(frozen=True)
class CharucoStereoDetectionSummary:
    detect_width: int
    image_size: list[int]
    scaled_to_image_size: bool

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class CharucoStereoMetadata:
    created_at: str
    left_dir: str
    right_dir: str
    intrinsics: CharucoStereoIntrinsicsSource
    detection: CharucoStereoDetectionSummary
    valid_pair_count: int
    pair_count: int
    per_pair: list[dict[str, Any]]

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "created_at": self.created_at,
            "left_dir": self.left_dir,
            "right_dir": self.right_dir,
            "intrinsics": self.intrinsics.to_json_dict(),
            "detection": self.detection.to_json_dict(),
            "valid_pair_count": self.valid_pair_count,
            "pair_count": self.pair_count,
            "per_pair": json_ready(self.per_pair),
        }
