from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from camera_calib_lab.contracts.status import ArtifactStatus, json_ready, utc_now_iso


@dataclass(frozen=True)
class ExperimentArtifact:
    kind: str
    path: Path
    description: str = ""

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class ExperimentResult:
    experiment_id: str
    run_id: str
    status: ArtifactStatus
    dataset: dict[str, Any]
    methods: tuple[str, ...]
    metrics: dict[str, Any]
    rankings: tuple[dict[str, Any], ...] = ()
    failures: tuple[dict[str, Any], ...] = ()
    artifacts: tuple[ExperimentArtifact, ...] = ()
    recommendation: str | None = None
    caveats: tuple[str, ...] = ()
    created_at: str = field(default_factory=utc_now_iso)
    schema_version: int = 1

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)
