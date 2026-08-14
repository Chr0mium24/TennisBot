from __future__ import annotations


def pose_coverage_proxy(view_count: int) -> float:
    return min(1.0, max(0.0, float(view_count) / 12.0))
