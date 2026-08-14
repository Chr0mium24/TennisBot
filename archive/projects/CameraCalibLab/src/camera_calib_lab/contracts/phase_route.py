from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from camera_calib_lab.contracts.status import ArtifactStatus, json_ready, utc_now_iso


Point2 = tuple[float, float]
Point3 = tuple[float, float, float]


@dataclass(frozen=True)
class PhaseControlPointObservation:
    control_point_id: int
    object_point_m: Point3
    truth_image_point_px: Point2
    coarse_image_point_px: Point2
    estimated_image_point_px: Point2 | None
    roi_truth_center_px: Point2
    roi_initial_center_px: Point2
    roi_estimated_center_px: Point2 | None
    roi_error_px: float | None
    selected_candidate: str | None = None
    photometric_residual_rms: float | None = None
    accepted: bool = True
    rejection_reason: str | None = None

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseObservationView:
    view_id: str
    camera_id: str
    frame_paths: tuple[Path, ...]
    points: tuple[PhaseControlPointObservation, ...]
    metrics: dict[str, Any] = field(default_factory=dict)
    accepted: bool = True
    rejection_reason: str | None = None

    def accepted_points(self) -> tuple[PhaseControlPointObservation, ...]:
        return tuple(point for point in self.points if point.accepted and point.estimated_image_point_px is not None)

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseObservation:
    observation_id: str
    method_id: str
    target_type: str
    topology: Literal["mono", "stereo"]
    image_size: tuple[int, int]
    views: tuple[PhaseObservationView, ...]
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)
    schema_version: int = 1

    def accepted_views(self) -> tuple[PhaseObservationView, ...]:
        return tuple(view for view in self.views if view.accepted and view.accepted_points())

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseRouteResult:
    route_id: str
    method_id: str
    status: ArtifactStatus
    accepted: bool
    dataset: dict[str, Any]
    metrics: dict[str, Any]
    validation: dict[str, Any] = field(default_factory=dict)
    gates: tuple[dict[str, Any], ...] = ()
    failures: tuple[dict[str, Any], ...] = ()
    artifacts: tuple[dict[str, Any], ...] = ()
    created_at: str = field(default_factory=utc_now_iso)
    schema_version: int = 1

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseFullBoardPhotometricResult:
    route_id: str
    method_id: str
    status: ArtifactStatus
    accepted: bool
    image_size: tuple[int, int]
    board_size_px: tuple[int, int]
    coarse_corners_px: tuple[Point2, ...]
    optimized_corners_px: tuple[Point2, ...]
    truth_corners_px: tuple[Point2, ...]
    metrics: dict[str, Any]
    selected_candidate: str | None = None
    candidates: tuple[dict[str, Any], ...] = ()
    gates: tuple[dict[str, Any], ...] = ()
    created_at: str = field(default_factory=utc_now_iso)
    schema_version: int = 1

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseRouteScorecard:
    scorecard_id: str
    route_id: str
    status: ArtifactStatus
    accepted: bool
    recommended_method: str | None
    metrics: dict[str, Any]
    stage_rows: tuple[dict[str, Any], ...]
    gates: tuple[dict[str, Any], ...]
    artifacts: tuple[dict[str, Any], ...] = ()
    created_at: str = field(default_factory=utc_now_iso)
    schema_version: int = 1

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseRouteReadiness:
    readiness_id: str
    route_id: str
    status: ArtifactStatus
    accepted: bool
    blockers: tuple[dict[str, Any], ...]
    warnings: tuple[dict[str, Any], ...] = ()
    next_actions: tuple[str, ...] = ()
    created_at: str = field(default_factory=utc_now_iso)
    schema_version: int = 1

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseRouteHandoff:
    handoff_id: str
    route_id: str
    status: ArtifactStatus
    accepted: bool
    summary: str
    recommended_method: str | None
    required_artifacts: tuple[dict[str, Any], ...]
    next_actions: tuple[str, ...] = ()
    created_at: str = field(default_factory=utc_now_iso)
    schema_version: int = 1

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)
