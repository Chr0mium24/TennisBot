from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ExperimentConfig:
    experiment_id: str
    title: str
    methods: tuple[str, ...]
    dataset: dict[str, Any] = field(default_factory=dict)
    hypothesis: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    outputs: dict[str, Any] = field(default_factory=dict)


def experiment_config_from_mapping(payload: dict[str, Any]) -> ExperimentConfig:
    return ExperimentConfig(
        experiment_id=str(payload["id"]),
        title=str(payload["title"]),
        hypothesis=str(payload.get("hypothesis", "")),
        dataset=dict(payload.get("dataset", {})),
        methods=tuple(str(item) for item in payload.get("methods", [])),
        metrics=dict(payload.get("metrics", {})),
        outputs=dict(payload.get("outputs", {})),
    )
