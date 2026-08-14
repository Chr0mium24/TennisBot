from __future__ import annotations


def condition_warning(condition_number: float | None, limit: float) -> bool:
    return condition_number is not None and condition_number > limit
