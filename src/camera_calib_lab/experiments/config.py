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
    validate_experiment_config_payload(payload)
    return ExperimentConfig(
        experiment_id=str(payload["id"]),
        title=str(payload["title"]),
        hypothesis=str(payload.get("hypothesis", "")),
        dataset=dict(payload.get("dataset", {})),
        methods=tuple(str(item) for item in payload.get("methods", [])),
        metrics=dict(payload.get("metrics", {})),
        outputs=dict(payload.get("outputs", {})),
    )


def validate_experiment_config_payload(payload: dict[str, Any]) -> None:
    for field_name in ("id", "title"):
        value = payload.get(field_name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"experiment config requires non-empty string field: {field_name}")

    methods = payload.get("methods")
    if not isinstance(methods, list) or not methods:
        raise ValueError("experiment config requires non-empty methods list")
    if not all(isinstance(item, str) and item.strip() for item in methods):
        raise ValueError("experiment config methods must be non-empty strings")

    for field_name in ("dataset", "metrics", "outputs"):
        value = payload.get(field_name, {})
        if not isinstance(value, dict):
            raise ValueError(f"experiment config field must be a mapping: {field_name}")
