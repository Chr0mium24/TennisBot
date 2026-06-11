from __future__ import annotations


def deterministic_holdout_indices(count: int, validation_count: int) -> tuple[tuple[int, ...], tuple[int, ...]]:
    validation_count = max(0, min(int(validation_count), int(count)))
    split = count - validation_count
    return tuple(range(split)), tuple(range(split, count))
