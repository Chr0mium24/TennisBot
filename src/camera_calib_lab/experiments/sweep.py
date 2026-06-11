from __future__ import annotations


def expand_single_factor(values: list[object]) -> list[dict[str, object]]:
    return [{"value": value} for value in values]
