from __future__ import annotations


def missing_frames(expected: list[str], existing: set[str]) -> list[str]:
    return [name for name in expected if name not in existing]
