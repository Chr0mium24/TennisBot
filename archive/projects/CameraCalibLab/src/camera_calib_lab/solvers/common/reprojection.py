from __future__ import annotations

from math import sqrt


def rms(values: list[float]) -> float | None:
    if not values:
        return None
    return sqrt(sum(value * value for value in values) / len(values))
