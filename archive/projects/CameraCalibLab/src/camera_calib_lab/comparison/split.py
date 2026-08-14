from __future__ import annotations


def deterministic_split(count: int, validation_ratio: float) -> tuple[tuple[int, ...], tuple[int, ...]]:
    validation_count = int(round(max(0.0, min(1.0, validation_ratio)) * count))
    split = count - validation_count
    return tuple(range(split)), tuple(range(split, count))
