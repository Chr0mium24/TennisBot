from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from camera_calib_lab.contracts.status import ArtifactStatus, json_ready, utc_now_iso


@dataclass(frozen=True)
class RuntimePackage:
    package_id: str
    status: ArtifactStatus
    source_run: Path
    files: tuple[Path, ...]
    verification: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)
    schema_version: int = 1

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)
