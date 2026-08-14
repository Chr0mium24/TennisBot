from __future__ import annotations


def pose_ids(count: int) -> list[str]:
    return [f"view{index + 1:03d}" for index in range(count)]
