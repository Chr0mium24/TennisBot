from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ExperimentConfig:
    experiment_id: str
    title: str
    methods: tuple[str, ...]
    dataset: dict[str, Any] = field(default_factory=dict)
